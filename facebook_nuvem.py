# -*- coding: utf-8 -*-
"""Copia para a Página do Facebook o que já saiu no Instagram (Reel e feed). Sem IA.

Segredo FB_TOKEN: token de usuário do sistema do Meta com pages_show_list,
pages_read_engagement e pages_manage_posts, com a Página atribuída.
Sem o segredo não faz nada. Só copia o que sair a partir da primeira ativação.
"""
import json, os, re, sys
from datetime import datetime
from pathlib import Path
import requests
import cta_site

AQUI = Path(__file__).resolve().parent
FEITOS = AQUI / "facebook_publicados.json"
PAGINA = "523238027548357"          # Martina Investimentos
API = "https://graph.facebook.com/v23.0"
MAX_POR_RODADA = 3


def chamar(metodo, url, **k):
    r = requests.request(metodo, url, timeout=300, **k)
    j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"].get("message", str(j["error"])))
    return j


def post(caminho, token, **dados):
    return chamar("POST", f"{API}/{caminho}", data={**dados, "access_token": token})


LINKS_POR_MES = 8   # o Facebook limita publicações de Página com link para fora


def legenda(slot, com_link=True):
    return cta_site.descricao(slot.get("legenda", ""), "fb", com_link=com_link, clicavel=True)


def publicar(token, slot, urls, com_link):
    videos = [u for u in urls if u.lower().endswith((".mp4", ".mov"))]
    if videos:
        ini = post(f"{PAGINA}/video_reels", token, upload_phase="start")
        chamar("POST", ini["upload_url"], headers={"Authorization": f"OAuth {token}", "file_url": videos[0]})
        post(f"{PAGINA}/video_reels", token, upload_phase="finish", video_id=ini["video_id"],
             video_state="PUBLISHED", description=legenda(slot, com_link))
        return ini["video_id"]
    if len(urls) == 1:
        return post(f"{PAGINA}/photos", token, url=urls[0], caption=legenda(slot, com_link))["id"]
    fotos = [post(f"{PAGINA}/photos", token, url=u, published="false")["id"] for u in urls]
    anexos = {f"attached_media[{i}]": json.dumps({"media_fbid": f}) for i, f in enumerate(fotos)}
    return post(f"{PAGINA}/feed", token, message=legenda(slot, com_link), **anexos)["id"]


def pendentes(manifest, publicados, feitos, desde):
    for nome, info in sorted(publicados.items(), key=lambda x: x[1].get("em", "")):
        slot = manifest["slots"].get(nome)
        if (slot and slot["tipo"] in ("reel", "feed") and not slot.get("teste") and not nome.startswith("teste_")
                and str(info.get("status", "")).startswith("publicado")
                and info.get("em", "") >= desde and nome not in feitos):
            yield nome, slot


def main():
    segredo = os.environ.get("FB_TOKEN", "").strip()
    if not segredo:
        print("Sem o segredo FB_TOKEN: Facebook ainda não ligado.")
        return 0
    token = chamar("GET", f"{API}/{PAGINA}", params={"fields": "access_token", "access_token": segredo})["access_token"]
    ler = lambda p, padrao: json.loads(p.read_text(encoding="utf-8")) if p.exists() else padrao
    estado = ler(FEITOS, {"desde": datetime.now().strftime("%Y-%m-%d %H:%M"), "posts": {}})
    manifest = ler(AQUI / "manifest.json", {})
    try:  # número para o relatório semanal
        estado["seguidores"] = chamar("GET", f"{API}/{PAGINA}", params={"fields": "followers_count", "access_token": token})["followers_count"]
    except Exception as e:
        print("seguidores: sem leitura", e)
    base, erros = manifest["base_url"].rstrip("/"), 0
    fila = list(pendentes(manifest, ler(AQUI / "publicados.json", {}), estado["posts"], estado["desde"]))
    for nome, slot in fila[:MAX_POR_RODADA]:
        try:
            urls = [a if a.startswith("http") else f"{base}/{a}" for a in slot["arquivos"]]
            mes = datetime.now().strftime("%Y-%m")
            com_link = sum(1 for p in estado["posts"].values() if p.get("link") and p["em"].startswith(mes)) < LINKS_POR_MES
            estado["posts"][nome] = {"em": datetime.now().strftime("%Y-%m-%d %H:%M"), "id": publicar(token, slot, urls, com_link), "link": com_link}
            print("PUBLICADO", nome)
        except Exception as e:
            erros += 1
            print("ERRO", nome, e)
    FEITOS.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(fila)} na fila, {erros} erro(s).")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
