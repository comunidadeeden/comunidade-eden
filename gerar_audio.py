#!/usr/bin/env python3
"""Gera o MP3 do Áudio Diário a partir de um texto, usando a voz clonada do Bruno no ElevenLabs.

Uso:
  python3 gerar_audio.py saidas/2026-11-26/texto.txt
  python3 gerar_audio.py saidas/2026-11-26/texto.txt --saida meu_audio.mp3

Precisa do arquivo .env nesta pasta com ELEVENLABS_API_KEY e ELEVENLABS_VOICE_ID.
Só usa a biblioteca padrão do Python (não precisa instalar nada).
"""
import argparse, json, os, sys, urllib.request, urllib.error

PASTA = os.path.dirname(os.path.abspath(__file__))


BITRATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
RATES = [44100, 48000, 32000, 0]


def limpar_mp3(b):
    """Tira a tag ID3 e o quadro Info/Xing do começo de um MP3.

    Cada parte que o ElevenLabs devolve tem um cabeçalho dizendo quantos quadros o arquivo tem.
    Se juntarmos as partes com esse cabeçalho, os players param no fim da primeira parte.
    """
    if b[:3] == b"ID3":
        tam = (b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9]
        b = b[10 + tam:]
    if len(b) > 4 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0:
        kbps = BITRATES[b[2] >> 4]
        taxa = RATES[(b[2] >> 2) & 3]
        if kbps and taxa:
            quadro = 144000 * kbps // taxa + ((b[2] >> 1) & 1)
            if b"Info" in b[:quadro] or b"Xing" in b[:quadro]:
                b = b[quadro:]
    return b


def carregar_env():
    caminho = os.path.join(PASTA, ".env")
    if os.path.exists(caminho):
        for linha in open(caminho, encoding="utf-8"):
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    carregar_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("texto", help="arquivo .txt com o roteiro")
    ap.add_argument("--saida", help="arquivo .mp3 de saída (padrão: audio.mp3 ao lado do texto)")
    a = ap.parse_args()

    chave = os.environ.get("ELEVENLABS_API_KEY")
    voz = os.environ.get("ELEVENLABS_VOICE_ID")
    if not chave or not voz:
        sys.exit("Faltam ELEVENLABS_API_KEY e/ou ELEVENLABS_VOICE_ID no arquivo .env")

    texto = open(a.texto, encoding="utf-8").read().strip()
    saida = a.saida or os.path.join(os.path.dirname(os.path.abspath(a.texto)), "audio.mp3")

    corpo = {
        "text": texto,
        "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
        "voice_settings": {
            "stability": float(os.environ.get("ELEVENLABS_STABILITY", "0.30")),
            "similarity_boost": float(os.environ.get("ELEVENLABS_SIMILARITY", "0.75")),
            "style": float(os.environ.get("ELEVENLABS_STYLE", "0.42")),
            "use_speaker_boost": True,
            "speed": float(os.environ.get("ELEVENLABS_SPEED", "1.0")),
        },
    }
    # Cada modelo aceita um máximo de caracteres por pedido: divide por parágrafos e junta os MP3s.
    # Pedaços curtos: num pedido longo a voz vai perdendo a entonação.
    v3 = corpo["model_id"] == "eleven_v3"
    padrao = "2800" if v3 else "600"
    limite = int(os.environ.get("ELEVENLABS_MAX_CHARS", padrao))
    partes, atual = [], ""
    for par in texto.split("\n\n"):
        if atual and len(atual) + len(par) + 2 > limite:
            partes.append(atual)
            atual = par
        else:
            atual = f"{atual}\n\n{par}" if atual else par
    partes.append(atual)

    audio = b""
    for i, parte in enumerate(partes, 1):
        corpo["text"] = parte
        if not v3:  # contexto para a emenda soar natural (o v3 não aceita)
            corpo["previous_text"] = partes[i - 2][-300:] if i > 1 else ""
            corpo["next_text"] = partes[i][:300] if i < len(partes) else ""
        req = urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voz}?output_format=mp3_44100_128",
            data=json.dumps(corpo).encode("utf-8"),
            headers={"xi-api-key": chave, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                audio += limpar_mp3(r.read())
        except urllib.error.HTTPError as e:
            sys.exit(f"Erro do ElevenLabs na parte {i}/{len(partes)} ({e.code}): {e.read().decode('utf-8', 'ignore')}")
        if len(partes) > 1:
            print(f"Parte {i}/{len(partes)} pronta (termina em {len(audio) / 16000:.1f}s)")
    with open(saida, "wb") as f:
        f.write(audio)
    print(f"Áudio salvo em: {saida}  ({len(texto)} caracteres usados)")


if __name__ == "__main__":
    main()
