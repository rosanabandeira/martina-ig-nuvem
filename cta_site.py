# -*- coding: utf-8 -*-
"""Descrição, chamada para o site e tela final dos vídeos no TikTok, YouTube e Facebook.

Rosana, 01/01/2027: cada vídeo com descrição própria, chamada clara e direcionado ao site.
Link não é clicável em Shorts nem em legenda do TikTok, por isso o endereço é curto
(martinacorretora.com.br/<rede>/<assunto>) e também aparece numa tela final do vídeo.
"""
import os, re, subprocess, tempfile, unicodedata
from pathlib import Path

DOMINIO = "martinacorretora.com.br"
SEGUNDOS_TELA = 3

# assunto: (palavras que o identificam, chamada, frase de busca, página do site)
# A ordem importa: o primeiro que aparecer no gancho vence; depois, no texto inteiro.
TEMAS = {
    "cotovia": (r"cotovia|arapanes", "Veja plantas, preços e unidades do Nex One Cotovia", "Apartamento na planta em Moema", "nex-one-cotovia"),
    "angelica": (r"angelica", "Veja plantas, preços e unidades do Nex One Angélica", "Studio na planta em Higienópolis", "nex-one-angelica"),
    "caiubi": (r"caiubi", "Veja plantas, preços e unidades do Nex One Caiubí", "Apartamento na planta em Perdizes", "nex-one-caiubi-perdizes"),
    "airbnb": (r"airbnb|temporada|short stay", "Antes de comprar para Airbnb, veja quais unidades podem", "Studio para Airbnb em São Paulo", "nr-airbnb-sao-paulo-vale-a-pena.html"),
    "siglas": (r"\bhis\b|\bhmp\b|\br2v\b|\bsigla", "Entenda HIS, HMP, R2V e NR em uma tabela", "O que é R2V, HIS, HMP e NR", "r2v-his-hmp-nr-sao-paulo.html"),
    "sair": (r"sair do aluguel|primeiro (ap|imovel|apartamento)|minha casa|mcmv|fgts", "Veja como sair do aluguel e comprar o primeiro apê", "Comprar o primeiro apartamento em São Paulo", "sair-do-aluguel-comprar-apartamento-sp.html"),
    "renda": (r"alug|renda|inquilino", "Veja quanto rende um studio alugado", "Quanto rende um studio alugado em São Paulo", "quanto-rende-aluguel-apartamento-sao-paulo.html"),
    "preco": (r"m²|metro quadrado|preco (do m|por)|tabela de preco", "Veja o preço do m² dos lançamentos por bairro", "Preço do m² em São Paulo", "preco-m2-lancamentos-sao-paulo.html"),
    "planta": (r"planta|lancamento|chave|incc|obra", "Veja como funciona o pagamento na planta, com um fluxo real", "Comprar apartamento na planta em São Paulo", "radar-comprar-na-planta-como-funciona-sp.html"),
    "studio": (r"studio|compacto|investi|valoriz|patrimonio", "Veja os studios à venda, com preço e entrada por bairro", "Studio para investir em São Paulo", "studios-para-investir-sao-paulo.html"),
    "imoveis": (r"$^", "Veja os imóveis disponíveis, com preço e entrada", "Imóveis à venda em São Paulo", "unidades-disponiveis.html"),
}

# chamadas que só fazem sentido no Instagram
SO_INSTAGRAM = re.compile(r"\bcomenta\b|comente\b|link (na|da) bio|\bdirect\b|\bsalva\b|salve este|"
                          r"\bmanda (esse|este|pra|para)|\bsegue?\b.{0,30}(pra|para|perfil)|marca (um|aquele|quem)|"
                          r"arrasta|desliza", re.I)


def _limpo(texto):
    return unicodedata.normalize("NFD", texto.lower().replace("m²", "m2")).encode("ascii", "ignore").decode()


def tema(legenda):
    gancho = next((l for l in (legenda or "").splitlines() if l.strip()), "")
    for texto in (gancho, legenda or ""):
        alvo = _limpo(re.sub(r"#\w+", "", texto))
        for nome, (padrao, *_) in TEMAS.items():
            if re.search(padrao.replace("m²", "m2"), alvo):
                return nome
    return "imoveis"


def separar(legenda):
    """Devolve (gancho, corpo, hashtags) sem as chamadas do Instagram."""
    hashtags = " ".join(dict.fromkeys(re.findall(r"#\w+", legenda or "")))
    paragrafos = []
    for linha in re.sub(r"#\w+", "", legenda or "").split("\n"):
        frases = re.split(r"(?<=[.!?…])\s+", linha.strip())
        frases = [f for f in frases if f and not SO_INSTAGRAM.search(f) and DOMINIO not in f
                  and not re.fullmatch(r"(?i)martina corretora\.?", f.strip())]
        if frases:
            paragrafos.append(" ".join(frases))
    gancho = paragrafos[0] if paragrafos else "Imóveis para investir em São Paulo"
    return gancho, "\n\n".join(paragrafos[1:]), hashtags


def endereco(rede, legenda):
    return f"{DOMINIO}/{rede}/{tema(legenda)}"


def descricao(legenda, rede, com_link=True, clicavel=False):
    """rede: yt, tt ou fb. clicavel=True escreve o endereço completo (vira link)."""
    gancho, corpo, hashtags = separar(legenda)
    _, chamada, busca, _ = TEMAS[tema(legenda)]
    url = endereco(rede, legenda)
    if com_link:
        cta = f"👉 {chamada}:\n{'https://' if clicavel else ''}{url}"
    else:
        cta = f"👉 {chamada}. Está no nosso site: busque Martina Corretora no Google."
    partes = [gancho, cta, corpo, f"{busca} · Martina Corretora", hashtags]
    return "\n\n".join(p for p in partes if p)


def _fonte():
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if os.path.exists(f):
            return f.replace("\\", "/").replace(":", "\\:")
    raise RuntimeError("sem fonte para a tela final")


def _sondar(arquivo, campos, fluxo="v:0"):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", fluxo, "-show_entries", campos,
                        "-of", "csv=p=0", str(arquivo)], capture_output=True, text=True, check=True)
    return r.stdout.strip().splitlines()


def com_tela_final(video, legenda, rede, saida):
    """Acrescenta ao fim do vídeo uma tela com a chamada e o endereço do site."""
    largura, altura = map(int, _sondar(video, "stream=width,height")[0].split(",")[:2])
    tem_audio = bool(_sondar(video, "stream=codec_type", "a:0"))
    duracao = float(_sondar(video, "format=duration")[0])
    _, chamada, _, _ = TEMAS[tema(legenda)]
    u = min(largura, altura) / 1080
    linhas, atual = [], ""
    for palavra in chamada.split():                       # quebra a chamada em linhas curtas
        if len(atual) + len(palavra) > 26 and atual:
            linhas.append(atual)
            atual = ""
        atual = f"{atual} {palavra}".strip()
    linhas.append(atual)
    textos = [(l, 60, "white") for l in linhas] + [("", 30, "white"), (DOMINIO, 58, "0xc9a84c"),
                                                   (f"/{rede}/{tema(legenda)}", 58, "0xc9a84c"),
                                                   ("", 30, "white"), ("Martina Corretora", 40, "white")]
    tmp = Path(tempfile.mkdtemp())
    total = sum(t[1] * 1.5 for t in textos) * u
    y, desenhos = altura / 2 - total / 2, []
    for i, (texto, tam, cor) in enumerate(textos):
        if texto:
            arq = tmp / f"{i}.txt"
            arq.write_text(texto, encoding="utf-8", newline="\n")
            caminho = str(arq).replace("\\", "/").replace(":", "\\:")
            desenhos.append(f"drawtext=fontfile='{_fonte()}':textfile='{caminho}':expansion=none:"
                            f"fontsize={int(tam * u)}:fontcolor={cor}:x=(w-text_w)/2:y={int(y)}")
        y += tam * 1.5 * u
    normal = f"scale={largura}:{altura},setsar=1,fps=30,format=yuv420p"
    entradas = ["-i", str(video), "-f", "lavfi", "-t", str(SEGUNDOS_TELA), "-i",
                f"color=c=0x0a0f0d:s={largura}x{altura}:r=30"]
    filtros = [f"[0:v]{normal}[v0]", f"[1:v]{','.join(desenhos)},setsar=1,format=yuv420p[v1]"]
    formato = "aformat=sample_rates=44100:channel_layouts=stereo"
    entradas += ["-f", "lavfi", "-t", str(SEGUNDOS_TELA), "-i", "anullsrc=r=44100:cl=stereo"]
    if tem_audio:
        filtros.append(f"[0:a]{formato}[a0]")
    else:
        entradas += ["-f", "lavfi", "-t", f"{duracao}", "-i", "anullsrc=r=44100:cl=stereo"]
        filtros.append(f"[3:a]{formato}[a0]")
    filtros += [f"[2:a]{formato}[a1]", "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]"]
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *entradas, "-filter_complex", ";".join(filtros),
                        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(saida)],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("ffmpeg tela final: " + r.stderr[-400:])
    return saida
