#!/usr/bin/env python3
"""Robô do Áudio Diário: escreve, revisa, gera a voz, hospeda e publica na plataforma.

  python3 automacao/rodar.py                    prepara o áudio de amanhã
  python3 automacao/rodar.py --data 2026-12-05
  python3 automacao/rodar.py --so-texto         só escreve e revisa; não gasta ElevenLabs nem publica
"""
import argparse, base64, json, os, re, subprocess, sys, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MODELO = "claude-opus-5-5"
BRT = timezone(timedelta(hours=-3))
OBRIGATORIAS = ["ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "WP_URL",
                "WP_USER", "WP_APP_PASSWORD", "EDEN_PUBLISH_URL", "AUDIO_PUBLISH_SECRET"]


def schema(campos):
    return {"type": "object", "properties": campos, "required": list(campos), "additionalProperties": False}


TXT = {"type": "string"}
ROTEIRO = schema({"tema": TXT, "conceito": TXT, "prometeu": TXT, "tema_do_banco": TXT,
                  "titulo": TXT, "descricao": TXT, "texto": TXT})
REVISAO = schema({"aprovado": {"type": "boolean"}, "problemas": {"type": "array", "items": TXT}})


def ler(nome):
    return (RAIZ / nome).read_text(encoding="utf-8")


def claude(sistema, pedido, formato):
    import anthropic
    with anthropic.Anthropic().beta.messages.stream(
        model=MODELO, max_tokens=32000, system=sistema,
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": formato}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        messages=[{"role": "user", "content": pedido}],
    ) as s:
        r = s.get_final_message()
    if r.stop_reason != "end_turn":
        raise RuntimeError(f"Claude parou com {r.stop_reason}")
    return json.loads("".join(b.text for b in r.content if b.type == "text"))


def linhas_historico(historico):
    linhas = [[c.strip() for c in l.strip().strip("|").split("|")] for l in historico.splitlines()]
    return [l for l in linhas if len(l) == 4 and re.match(r"\d{4}-\d{2}-\d{2}$", l[0])]


def problemas_do_texto(r, historico):
    t, p = r["texto"], []
    n = len(t.split())
    if not 680 <= n <= 1120:
        p.append(f"O texto tem {n} palavras; precisa ter de 700 a 1.100.")
    if re.search(r"[\[\]*#_<>|]", t):
        p.append("Há marcação (colchete, asterisco etc.) no texto.")
    if any(ord(c) >= 0x1F000 for c in t):
        p.append("Há emoji no texto.")
    if "Bom dia, mulheres do Eden" not in t:
        p.append("Falta a abertura 'Bom dia, mulheres do Eden'.")
    if not re.search(r"(tamo|estamos) juntos?", t[-500:], re.I):
        p.append("Falta o fechamento 'Tamo junto' ou 'Estamos juntos'.")
    if re.search(r"\bontem\b|\bhoje é (dia|segunda|terça|quarta|quinta|sexta|sábado|domingo)", t, re.I):
        p.append("Cita 'ontem' ou a data de hoje.")
    usados = {l[2].lower() for l in linhas_historico(historico)}
    if r["conceito"].strip().lower() in usados:
        p.append("O conceito batizado já foi usado.")
    for campo in ("tema", "conceito", "titulo", "texto"):
        if not r[campo].strip():
            p.append(f"O campo {campo} está vazio.")
    if len(r["titulo"]) > 70 or len(r["descricao"]) > 200:
        p.append("Título (70) ou descrição (200 caracteres) longos demais.")
    return p


def escrever():
    guia, historico = ler("GUIA_DE_ESTILO.md"), ler("historico.md")
    exemplos = "\n\n".join(f"### {f.name}\n{f.read_text(encoding='utf-8')}" for f in sorted((RAIZ / "exemplos").glob("*.txt")))
    sistema = (
        "Você escreve o Áudio Diário do Bruno Simplício para as mulheres do Eden. O texto vai direto para a voz "
        "clonada e é publicado sem revisão humana: na dúvida, seja conservador. Nenhum fato do dia foi fornecido, "
        "então não invente números, membras, acontecimentos nem experiências do Bruno; onde o guia pede um gatilho "
        "real, use situação universal ('tem gente que...'). A seção Limites não tem exceção. Evite dia da semana, "
        "'ontem' e 'hoje é'. O gancho precisa se entender como pergunta mesmo lido sem entonação. Corte frases de "
        "redação escolar ou de IA.\n\n"
        f"# GUIA\n{guia}\n\n# EXEMPLOS REAIS\n{exemplos}")
    pedido = (
        "Escreva o próximo áudio. Tema: se a ÚLTIMA linha do histórico prometeu algo para amanhã, cumpra; senão use "
        "um tema não riscado do banco; se acabarem, crie um dentro de 'Temas que sempre voltam'. Se um tema do banco "
        "esbarrar nos Limites (política, por exemplo), pule. Não repita tema nem conceito.\n"
        "Campos: tema; conceito (nome batizado); prometeu (só se o texto antecipar o próximo tema, senão '—'); "
        "tema_do_banco (linha exata do banco, sem o hífen, ou vazio); titulo (até 70 caracteres); descricao (uma "
        "frase convidativa, até 200); texto (700 a 1.100 palavras, parágrafos separados por linha em branco, "
        "cada parágrafo com até 600 caracteres).\n\n"
        f"# HISTÓRICO\n{historico}\n\n# BANCO DE TEMAS\n{ler('temas.md')}")
    atual = pedido
    for tentativa in range(1, 4):
        r = claude(sistema, atual, ROTEIRO)
        problemas = problemas_do_texto(r, historico)
        if not problemas:
            rev = claude(
                "Você é o revisor final, rigoroso, de um áudio publicado sem revisão humana. Reprove apenas por: "
                "violar os Limites do guia; afirmar como real um fato, número, história, estatística ou experiência do "
                "Bruno que não foi fornecido (nenhum foi); atribuir citação duvidosa; promessa de cura; humilhação; "
                "repetir tema do histórico; gancho que não soa como pergunta. Não reprove por gosto.",
                f"# GUIA\n{guia}\n\n# HISTÓRICO\n{historico}\n\n# ROTEIRO\n{json.dumps(r, ensure_ascii=False)}", REVISAO)
            problemas = [] if rev["aprovado"] else (rev["problemas"] or ["Reprovado sem motivo informado."])
        if not problemas:
            return r
        print(f"Tentativa {tentativa} reprovada ({len(problemas)} problema(s)).")
        atual = (f"{pedido}\n\n# VERSÃO REPROVADA\n{json.dumps(r, ensure_ascii=False)}\n\n# CORRIJA\n- " + "\n- ".join(problemas))
    sys.exit("Nenhuma versão passou na revisão. Nada foi publicado.")


def http(url, metodo="GET", dados=None, **cabecalhos):
    req = urllib.request.Request(url, data=dados, method=metodo, headers={
        "User-Agent": "audio-diario/1.0", **{k.replace("_", "-"): v for k, v in cabecalhos.items()}})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.status, r.headers, (r.read() if metodo != "HEAD" else b"")


def auth_wp():
    return "Basic " + base64.b64encode(f"{os.environ['WP_USER']}:{os.environ['WP_APP_PASSWORD']}".encode()).decode()


def auth_eden():
    return "Bearer " + os.environ["AUDIO_PUBLISH_SECRET"]


def wp(caminho):
    return os.environ["WP_URL"].rstrip("/") + "/wp-json/wp/v2/" + caminho


def ja_publicado(data_br):
    return json.loads(http(f"{os.environ['EDEN_PUBLISH_URL']}?date={data_br}", Authorization=auth_eden())[2])["exists"]


def hospedar(mp3, data):
    _, _, corpo = http(wp("media"), "POST", mp3.read_bytes(), Authorization=auth_wp(), Content_Type="audio/mpeg",
                       Content_Disposition=f'attachment; filename="audio-diario-{data}.mp3"')
    url = json.loads(corpo)["source_url"]
    status, cab, _ = http(url, "HEAD")
    if status != 200 or not cab.get("Content-Type", "").startswith("audio/"):
        sys.exit("O áudio subiu, mas a URL não responde como áudio.")
    return url


def registrar(data, r):
    limpo = lambda s: re.sub(r"\s*[|\n]\s*", " ", s).strip() or "—"
    h = ler("historico.md").rstrip("\n")
    linha = f"| {data} | {limpo(r['tema'])} | {limpo(r['conceito'])} | {limpo(r['prometeu'])} |"
    (RAIZ / "historico.md").write_text(f"{h}\n{linha}\n", encoding="utf-8")
    item = r["tema_do_banco"].strip()
    if item:
        dia = f"{data[8:]}/{data[5:7]}"
        temas = [f"- ~~{item}~~ (usado em {dia})" if l.strip() == f"- {item}" else l for l in ler("temas.md").split("\n")]
        (RAIZ / "temas.md").write_text("\n".join(temas), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--so-texto", action="store_true")
    a = ap.parse_args()
    agora = datetime.now(BRT)
    dia = datetime.strptime(a.data, "%Y-%m-%d") if a.data else agora + timedelta(days=1)
    data, data_br = dia.strftime("%Y-%m-%d"), dia.strftime("%d-%m-%Y")
    if a.so_texto:
        print(json.dumps(escrever(), ensure_ascii=False, indent=2))
        return
    faltam = [v for v in OBRIGATORIAS if not os.environ.get(v)]
    if faltam:
        sys.exit("Faltam variáveis: " + ", ".join(faltam))
    # Confere tudo antes de gastar créditos.
    if ja_publicado(data_br):
        print(f"{data_br} já tem áudio. Nada a fazer.")
        return
    http(wp("users/me"), Authorization=auth_wp())
    r = escrever()
    pasta = RAIZ / "saidas" / data
    pasta.mkdir(parents=True, exist_ok=True)
    texto, mp3 = pasta / "texto-robo.txt", pasta / "audio-robo.mp3"
    texto.write_text(r["texto"].strip() + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(RAIZ / "gerar_audio.py"), str(texto), "--saida", str(mp3)], check=True)
    if mp3.stat().st_size < 3_000_000:  # 128 kbps: menos de ~3 minutos é áudio cortado
        sys.exit("O áudio saiu curto demais. Nada foi publicado.")
    url = hospedar(mp3, data)
    corpo = {"date": data_br, "title": r["titulo"], "subtitle": "Mensagem Diária • O Despertar",
             "description": r["descricao"], "audioUrl": url, "script": r["texto"].strip()}
    try:
        http(os.environ["EDEN_PUBLISH_URL"], "POST", json.dumps(corpo).encode(), Authorization=auth_eden(),
             Content_Type="application/json")
    except urllib.error.HTTPError as e:
        if e.code == 409:
            print("Alguém cadastrou um áudio nesse meio-tempo; mantive o que já estava.")
            return
        raise
    registrar(data, r)
    print(f"Publicado: {data_br}")


if __name__ == "__main__":
    main()
