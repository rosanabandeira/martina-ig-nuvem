# -*- coding: utf-8 -*-
"""
youtube_espelho.py - espelha no YouTube (canal @martinaoneimoveis, conta martina.one9)
o que ja saiu no Instagram: Reel vira Short E video normal (deitado, 16:9); carrossel/feed vira Short de fotos em sequencia.
Sem IA. Usa a API oficial do YouTube (projeto Google Cloud "martina-seo").

Enquanto o YouTube nao aprovar a auditoria do projeto, todo upload pela API sai PRIVADO.
Por isso o robo so PREPARA os videos (pasta fila/) ate existir o arquivo LIBERADO.txt
nesta pasta. Quando a aprovacao chegar: criar LIBERADO.txt e a fila sai sozinha.

Uso:
    python youtube_espelho.py login            # 1x: abre o navegador pra autorizar a conta martina.one9
    python youtube_espelho.py rodada           # prepara o que saiu no IG; publica se LIBERADO.txt existir
    python youtube_espelho.py teste            # sobe 1 video PRIVADO de teste e apaga em seguida
"""
import os, sys, json, subprocess, tempfile, urllib.request, re
from pathlib import Path
from datetime import datetime, timedelta
import cta_site

AQUI = Path(__file__).resolve().parent
REPO = AQUI  # versao da nuvem: roda dentro do proprio repositorio (GitHub Actions)
TMP = Path(tempfile.mkdtemp())
CLIENTE = TMP / "client_secret.json"
TOKEN = TMP / "token.json"   # escrito a partir do segredo YT_TOKEN
FEITOS = AQUI / "youtube_publicados.json"
MIDIA = TMP / "midia"
FILA = TMP / "fila"
LOG = TMP / "youtube.log"
LIBERADO = AQUI / "LIBERADO.txt"
ESCOPOS = ["https://www.googleapis.com/auth/youtube"]
MAX_POR_RODADA = 3          # cota da API: ~6 uploads/dia
SEG_POR_FOTO = 4
CATEGORIA = "22"            # People & Blogs


def log(msg):
    linha = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(linha, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def ler_json(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return padrao


def credenciais(interativo=False):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    cred = Credentials.from_authorized_user_file(str(TOKEN), ESCOPOS) if TOKEN.exists() else None
    if cred and cred.expired and cred.refresh_token:
        try:
            cred.refresh(Request())
        except Exception:
            cred = None
    if not cred or not cred.valid:
        if not interativo:
            raise RuntimeError("SESSAO EXPIRADA - rodar: python youtube_espelho.py login")
        from google_auth_oauthlib.flow import InstalledAppFlow
        fluxo = InstalledAppFlow.from_client_secrets_file(str(CLIENTE), ESCOPOS)
        cred = fluxo.run_local_server(port=0, prompt="consent", login_hint="martina.one9@gmail.com",
                                       open_browser=False, timeout_seconds=1800)
    TOKEN.write_text(cred.to_json(), encoding="utf-8")
    return cred


def servico(interativo=False):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=credenciais(interativo), cache_discovery=False)


REDIRECT = "http://localhost:8765/"
PENDENTE = AQUI / "login_pendente.json"


def login_link():
    """Gera o link de autorizacao (o navegador volta pra localhost com ?code=...)."""
    from google_auth_oauthlib.flow import Flow
    fluxo = Flow.from_client_secrets_file(str(CLIENTE), ESCOPOS, redirect_uri=REDIRECT, autogenerate_code_verifier=True)
    url, state = fluxo.authorization_url(access_type="offline", prompt="consent", login_hint="martina.one9@gmail.com")
    PENDENTE.write_text(json.dumps({"state": state, "verifier": fluxo.code_verifier}), encoding="utf-8")
    print(url)


def login_codigo(url_volta):
    """Troca o ?code= da URL de volta pelo token salvo."""
    from google_auth_oauthlib.flow import Flow
    p = json.loads(PENDENTE.read_text(encoding="utf-8"))
    fluxo = Flow.from_client_secrets_file(str(CLIENTE), ESCOPOS, redirect_uri=REDIRECT, state=p["state"])
    fluxo.code_verifier = p["verifier"]
    fluxo.fetch_token(authorization_response=url_volta.replace("http://", "https://"))
    TOKEN.write_text(fluxo.credentials.to_json(), encoding="utf-8")
    PENDENTE.unlink()
    login()


def login():
    yt = servico(interativo=True)
    canal = yt.channels().list(part="snippet", mine=True).execute()["items"][0]
    log(f"LOGADO no canal: {canal['snippet']['title']}")


# ---------- preparar video ----------

def baixar(nome, slot, base):
    pasta = MIDIA / nome
    pasta.mkdir(parents=True, exist_ok=True)
    arqs = []
    for a in slot["arquivos"]:
        url = a if a.startswith("http") else f"{base}/{a}"
        destino = pasta / url.rsplit("/", 1)[-1]
        if not destino.exists() or destino.stat().st_size == 0:
            urllib.request.urlretrieve(url, destino)
        arqs.append(destino)
    return arqs


def ffmpeg(args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg: " + r.stderr[-400:])


# fundo desfocado + imagem inteira no centro, 1080x1920 (formato Short)
VERTICAL = ("split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3[f];"
            "[b]scale=1080:1920:force_original_aspect_ratio=decrease[m];[f][m]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p")
# mesmo esquema em 1920x1080 (video normal, aba Videos do canal)
DEITADO = VERTICAL.replace("1080:1920", "1920:1080")
SUFIXO_VIDEO = "__video"      # chave em youtube_publicados.json para a versao video normal do Reel


def preparar(chave, slot, base):
    FILA.mkdir(exist_ok=True)
    saida = FILA / f"{chave}.mp4"
    nome = chave.removesuffix(SUFIXO_VIDEO)
    filtro = DEITADO if chave.endswith(SUFIXO_VIDEO) else VERTICAL
    if saida.exists() and saida.stat().st_size > 0:
        return saida
    arqs = baixar(nome, slot, base)
    videos = [a for a in arqs if a.suffix.lower() in (".mp4", ".mov", ".m4v")]
    if videos:
        ffmpeg(["-i", str(videos[0]), "-vf", filtro.replace(",fps=30", ""), "-t", "180" if filtro is VERTICAL else "900",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "128k", str(saida)])
    else:
        fotos = [a for a in arqs if a.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
        if not fotos:
            raise RuntimeError("slot sem foto nem video")
        seg = max(SEG_POR_FOTO, 8 / len(fotos))
        entradas, filtros = [], []
        for i, f in enumerate(fotos):
            entradas += ["-loop", "1", "-t", f"{seg}", "-i", str(f)]
            filtros.append(f"[{i}:v]{VERTICAL}[v{i}]")
        junta = "".join(f"[v{i}]" for i in range(len(fotos))) + f"concat=n={len(fotos)}:v=1:a=0[out]"
        ffmpeg([*entradas, "-f", "lavfi", "-t", f"{seg * len(fotos)}", "-i", "anullsrc=r=44100:cl=stereo",
                "-filter_complex", ";".join(filtros) + ";" + junta, "-map", "[out]", "-map", f"{len(fotos)}:a",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-shortest", str(saida)])
    # tela final com o endereço do site (01/01/2027); se falhar, publica o vídeo sem ela
    try:
        com = saida.with_name(saida.stem + "_site.mp4")
        cta_site.com_tela_final(saida, slot.get("legenda", ""), "yt", com)
        com.replace(saida)
    except Exception as e:
        log(f"sem tela final em {chave}: {e}")
    log(f"Preparado {chave} -> fila/{saida.name}")
    return saida


def adaptar(texto, atalho):
    """"link da bio" só existe no Instagram: troca pelo endereço, que leva à mesma página de links."""
    return re.sub(r"link (da|na) bio", f"link martinacorretora.com.br/{atalho}", texto, flags=re.I)


def titulo_e_descricao(slot, short=True):
    legenda = (slot.get("legenda") or "").strip()
    primeira = re.sub(r"[<>]", "", cta_site.separar(legenda)[0])
    titulo = primeira if len(primeira) <= 90 else primeira[:87].rsplit(" ", 1)[0] + "..."
    if short:
        titulo = f"{titulo} #Shorts"[:100]
    descricao = re.sub(r"[<>]", "", cta_site.descricao(legenda, "yt", clicavel=not short))[:4900]
    tags = list(dict.fromkeys(t.lower() for t in re.findall(r"#(\w+)", legenda)))[:15]
    return titulo, descricao, tags


def subir(yt, arquivo, titulo, descricao, tags, privacidade):
    from googleapiclient.http import MediaFileUpload
    corpo = {
        "snippet": {"title": titulo, "description": descricao, "tags": tags,
                    "categoryId": CATEGORIA, "defaultLanguage": "pt-BR"},
        "status": {"privacyStatus": privacidade, "selfDeclaredMadeForKids": False},
    }
    req = yt.videos().insert(part="snippet,status", body=corpo,
                             media_body=MediaFileUpload(str(arquivo), mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp


def atualizar_antigos(maximo=15):
    """Troca a descrição dos vídeos já publicados, aos poucos (cada troca gasta cota da API)."""
    manifest = json.loads((REPO / "manifest.json").read_text(encoding="utf-8"))
    feitos = ler_json(FEITOS, {})
    falta = [k for k, v in feitos.items() if v.get("id") and not v.get("desc_v2")
             and (manifest["slots"].get(k.removesuffix(SUFIXO_VIDEO), {}).get("legenda") or "").strip()][-maximo:]
    if not falta:
        return
    yt = servico()
    itens = yt.videos().list(part="snippet", id=",".join(feitos[k]["id"] for k in falta)).execute()["items"]
    atuais = {i["id"]: i["snippet"] for i in itens}
    for k in falta:
        v = feitos[k]
        antigo = atuais.get(v["id"])
        if antigo:
            _, desc, _ = titulo_e_descricao(manifest["slots"][k.removesuffix(SUFIXO_VIDEO)], short=not k.endswith(SUFIXO_VIDEO))
            novo = {x: antigo[x] for x in ("title", "categoryId", "tags", "defaultLanguage") if x in antigo}
            try:
                yt.videos().update(part="snippet", body={"id": v["id"], "snippet": {**novo, "description": desc}}).execute()
            except Exception as e:
                log(f"ERRO ao atualizar descrição de {k}: {e}")
                break
            v["desc_antiga"] = antigo.get("description", "")
            log(f"descrição atualizada: {k}")
        v["desc_v2"] = True
        FEITOS.write_text(json.dumps(feitos, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- rodada ----------

def pendentes(manifest, feitos):
    pub = ler_json(REPO / "publicados.json", {})
    cfg = ler_json(AQUI / "youtube_config.json", {})
    inicio = cfg.get("espelhar_desde", "2026-11-24")
    inicio_reels = cfg.get("reels_desde", "2026-10-01")   # Reels antigos tambem vao (Short + video)
    fila, atrasados = [], []
    # mais novo primeiro (20/12/2026): conteudo de hoje nao pode esperar o backlog antigo
    # esvaziar pra sair - cresce a frequencia so se o que e novo sai no mesmo dia.
    for nome, info in sorted(pub.items(), key=lambda x: x[1].get("em", ""), reverse=True):
        slot = manifest["slots"].get(nome)
        if not slot or slot["tipo"] not in ("reel", "feed", "story") or nome.startswith("st45_"):  # st45_ repete o d45_
            continue
        if not str(info.get("status", "")).startswith("publicado"):
            continue
        if info.get("em", "") < (inicio_reels if slot["tipo"] == "reel" else inicio):
            continue
        # 30/12/2026 (Rosana): so Reel em pe, com legenda; sem foto, sem versao deitada, sem acervo antigo
        if slot["tipo"] != "reel" or not slot.get("legenda", "").strip() or info.get("em", "") < "2026-12-30":
            continue
        chaves = [nome]
        (fila if info.get("em", "") >= inicio else atrasados).extend(c for c in chaves if c not in feitos)
    fila.sort(key=lambda c: (c.startswith("teste_"), not c.startswith("d45_")))  # d45_ na frente da cota  # o de teste vai pro fim da fila (nao e prioridade)
    return fila + atrasados   # o que e novo sai primeiro; Reels antigos vao entrando depois


def rodada():
    manifest = json.loads((REPO / "manifest.json").read_text(encoding="utf-8"))
    base = manifest["base_url"].rstrip("/")
    feitos = ler_json(FEITOS, {})
    fila = pendentes(manifest, feitos)
    if not fila:
        log("Nada novo pro YouTube.")
        return 0
    erros = 0
    prontos = []
    for nome in fila[:MAX_POR_RODADA]:
        try:
            prontos.append((nome, preparar(nome, manifest["slots"][nome.removesuffix(SUFIXO_VIDEO)], base)))
        except Exception as e:
            erros += 1
            log(f"ERRO ao preparar {nome}: {e}")
    yt = servico()
    for nome, arq in prontos[:MAX_POR_RODADA]:
        try:
            video = nome.endswith(SUFIXO_VIDEO)
            titulo, desc, tags = titulo_e_descricao(manifest["slots"][nome.removesuffix(SUFIXO_VIDEO)], short=not video)
            r = subir(yt, arq, titulo, desc, tags, "public")
            st = r.get("status", {}).get("privacyStatus")
            feitos[nome] = {"em": datetime.now().strftime("%Y-%m-%d %H:%M"), "id": r["id"], "status": st}
            FEITOS.write_text(json.dumps(feitos, ensure_ascii=False, indent=1), encoding="utf-8")
            link = f"https://youtube.com/watch?v={r['id']}" if video else f"https://youtube.com/shorts/{r['id']}"
            log(f"PUBLICADO {nome} -> {link} ({st})")
            if st != "public":
                log("ATENCAO: YouTube deixou o video privado - auditoria ainda nao vale? Parando.")
                break
        except Exception as e:
            erros += 1
            log(f"ERRO ao publicar {nome}: {e}")
            if "SESSAO EXPIRADA" in str(e) or "quotaExceeded" in str(e):
                break
    return erros


def teste():
    manifest = json.loads((REPO / "manifest.json").read_text(encoding="utf-8"))
    base = manifest["base_url"].rstrip("/")
    nome = [k for k, v in manifest["slots"].items() if v["tipo"] == "feed"][-1]
    arq = preparar(nome, manifest["slots"][nome], base)
    yt = servico()
    titulo, desc, tags = titulo_e_descricao(manifest["slots"][nome])
    r = subir(yt, arq, "[TESTE] " + titulo[:80], desc, tags, "private")
    log(f"TESTE ok: video {r['id']} subiu ({r['status']['privacyStatus']}). Apagando...")
    yt.videos().delete(id=r["id"]).execute()
    log("TESTE: video de teste apagado.")


def teste_video():
    manifest = json.loads((REPO / "manifest.json").read_text(encoding="utf-8"))
    base = manifest["base_url"].rstrip("/")
    nome = [k for k, v in manifest["slots"].items() if v["tipo"] == "reel"][-1]
    arq = preparar(nome + SUFIXO_VIDEO, manifest["slots"][nome], base)
    yt = servico()
    titulo, desc, tags = titulo_e_descricao(manifest["slots"][nome], short=False)
    r = subir(yt, arq, "[TESTE] " + titulo[:80], desc, tags, "private")
    log(f"TESTE video ok: {r['id']} subiu ({r['status']['privacyStatus']}). Apagando...")
    yt.videos().delete(id=r["id"]).execute()
    log("TESTE video: apagado.")


if __name__ == "__main__":
    segredo = os.environ.get("YT_TOKEN", "").strip()
    if not segredo:
        print("Sem o segredo YT_TOKEN: nada a fazer (o robo do computador continua valendo).")
        sys.exit(0)
    TOKEN.write_text(segredo, encoding="utf-8")
    servico()  # falha aqui se o token nao servir, sem marcar a nuvem como ativa
    (AQUI / "youtube_nuvem_ativa.txt").write_text("o robo local para quando este arquivo existe\n", encoding="utf-8")
    erros = rodada()
    try:
        atualizar_antigos()
    except Exception as e:
        log(f"descrições antigas: {e}")
    sys.exit(1 if erros else 0)
