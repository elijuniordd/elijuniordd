"""Xadrez da comunidade no perfil do GitHub.

Cada lance chega como um pedido (issue) com título "xadrez|e2e4".
Este script confere o lance, atualiza a partida, redesenha o tabuleiro
e reescreve a seção do xadrez no README.

Uso no GitHub Actions: python xadrez/jogo.py
Variáveis: ISSUE_TITLE, ISSUE_USER, ISSUE_NUMBER, REPO, REPO_OWNER, RESPOSTA
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pecas import CHEIA, VAZADA  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ESTADO = RAIZ / "xadrez" / "estado.json"
TABULEIRO = RAIZ / "assets" / "xadrez.svg"
README = RAIZ / "README.md"
INICIO, FIM = "<!-- XADREZ:INICIO -->", "<!-- XADREZ:FIM -->"

# Cores do tema saca de café
CASA_CLARA, CASA_ESCURA = "#E3C995", "#B08A52"
MOLDURA, TINTA = "#2F529E", "#1F3A75"
PECA_CLARA, CONTORNO_CLARO = "#FBF3E2", "#3B2A15"
PECA_ESCURA, CONTORNO_ESCURO = "#2F529E", "#F3E3C0"
DESTAQUE, XEQUE = "#2F529E", "#A8322D"

PROMOCAO = {"q": "Dama", "r": "Torre", "b": "Bispo", "n": "Cavalo"}
NOME_PECA = {"K": "Rei", "Q": "Dama", "R": "Torre", "B": "Bispo", "N": "Cavalo", "P": "Peão"}


def estado_inicial():
    return {"fen": chess.STARTING_FEN, "lances": [], "partidas": [], "jogadores": {}}


def carregar():
    if ESTADO.exists():
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    return estado_inicial()


def salvar(est):
    ESTADO.write_text(json.dumps(est, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def resultado(board):
    if not board.is_game_over(claim_draw=False):
        return None
    out = board.outcome()
    if out.winner is True:
        return "1-0", "As brancas venceram por xeque-mate."
    if out.winner is False:
        return "0-1", "As pretas venceram por xeque-mate."
    motivos = {
        chess.Termination.STALEMATE: "afogamento",
        chess.Termination.INSUFFICIENT_MATERIAL: "material insuficiente",
        chess.Termination.SEVENTYFIVE_MOVES: "regra dos 75 lances",
        chess.Termination.FIVEFOLD_REPETITION: "repetição de posição",
    }
    return "½-½", f"Empate por {motivos.get(out.termination, 'regra do jogo')}."


# ---------- desenho do tabuleiro ----------

def desenhar(board, ultimo=None):
    casa, borda = 60, 28
    lado = casa * 8 + borda * 2
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{lado}" height="{lado}" '
         f'viewBox="0 0 {lado} {lado}" role="img" aria-label="Tabuleiro de xadrez">',
         '<defs><pattern id="trama" width="6" height="6" patternUnits="userSpaceOnUse">'
         '<path d="M0 3H6M3 0V6" stroke="#000" stroke-opacity=".05" stroke-width="1"/>'
         '</pattern></defs>',
         f'<rect width="{lado}" height="{lado}" rx="14" fill="{MOLDURA}"/>']
    destacadas = set()
    if ultimo:
        destacadas = {ultimo.from_square, ultimo.to_square}
    rei_em_xeque = board.king(board.turn) if board.is_check() else None
    for linha in range(8):
        for coluna in range(8):
            sq = chess.square(coluna, 7 - linha)
            x, y = borda + coluna * casa, borda + linha * casa
            cor = CASA_CLARA if (linha + coluna) % 2 == 0 else CASA_ESCURA
            p.append(f'<rect x="{x}" y="{y}" width="{casa}" height="{casa}" fill="{cor}"/>')
            if sq in destacadas:
                p.append(f'<rect x="{x}" y="{y}" width="{casa}" height="{casa}" fill="{DESTAQUE}" fill-opacity=".28"/>')
            if sq == rei_em_xeque:
                p.append(f'<rect x="{x}" y="{y}" width="{casa}" height="{casa}" fill="{XEQUE}" fill-opacity=".55"/>')
    p.append(f'<rect x="{borda}" y="{borda}" width="{casa * 8}" height="{casa * 8}" fill="url(#trama)"/>')
    for sq, peca in board.piece_map().items():
        coluna, linha = chess.square_file(sq), 7 - chess.square_rank(sq)
        x, y = borda + coluna * casa, borda + linha * casa
        k = casa / 100
        t = f'transform="translate({x} {y}) scale({k:.2f})"'
        letra = peca.symbol().upper()
        if peca.color == chess.WHITE:
            p.append(f'<g {t}><path d="{CHEIA[letra]}" fill="{PECA_CLARA}"/>'
                     f'<path d="{VAZADA[letra]}" fill="{CONTORNO_CLARO}"/></g>')
        else:
            p.append(f'<g {t}><path d="{CHEIA[letra]}" fill="{PECA_ESCURA}" stroke="{CONTORNO_ESCURO}" '
                     f'stroke-width="2.2" stroke-linejoin="round" paint-order="stroke"/></g>')
    estilo = 'font-family="Inter, Segoe UI, Helvetica, Arial, sans-serif" font-size="14" font-weight="600" fill="#F3E3C0" text-anchor="middle"'
    for i in range(8):
        cx = borda + i * casa + casa / 2
        p.append(f'<text x="{cx}" y="{borda - 9}" {estilo}>{"abcdefgh"[i]}</text>')
        p.append(f'<text x="{cx}" y="{lado - 9}" {estilo}>{"abcdefgh"[i]}</text>')
        cy = borda + i * casa + casa / 2 + 5
        p.append(f'<text x="{borda / 2}" y="{cy}" {estilo}>{8 - i}</text>')
        p.append(f'<text x="{lado - borda / 2}" y="{cy}" {estilo}>{8 - i}</text>')
    p.append("</svg>")
    TABULEIRO.write_text("\n".join(p) + "\n", encoding="utf-8")


# ---------- seção do README ----------

def link_lance(repo, uci):
    titulo = quote(f"xadrez|{uci}", safe="")
    acao = "começar uma partida nova" if uci == "novo" else f"jogar {uci}"
    corpo = quote(f"Clique em Create (ou Submit new issue) para {acao}. Não precisa escrever nada.", safe="")
    return f"https://github.com/{repo}/issues/new?title={titulo}&body={corpo}"


def secao(board, est, repo):
    fim = resultado(board)
    vez = "brancas" if board.turn == chess.WHITE else "pretas"
    n = len(est["lances"])
    linhas = [INICIO, "", "<div>", "", ":chess_pawn:&nbsp;Xadrez da comunidade:", "", '<div align="center">', "",
              f'<img src="assets/xadrez.svg?lance={n}" width="420" alt="Tabuleiro da partida em andamento"/>', "", "</div>", ""]
    if fim:
        linhas += [f"**Fim de jogo: {fim[0]}.** {fim[1]}", "",
                   f"[:arrows_counterclockwise: Começar uma partida nova]({link_lance(repo, 'novo')})", ""]
    else:
        aviso = " **Xeque!**" if board.is_check() else ""
        linhas += [f"Qualquer pessoa pode jogar. É a vez das **{vez}**.{aviso} "
                   "Clique num lance: abre um pedido pronto no GitHub, é só enviar. "
                   "Em menos de um minuto o tabuleiro se atualiza.", ""]
        por_origem = {}
        for lance in board.legal_moves:
            por_origem.setdefault(lance.from_square, []).append(lance)
        linhas += ["| Peça | De | Para |", "| :-: | :-: | :-- |"]
        for origem in sorted(por_origem, key=lambda s: (chess.square_file(s), chess.square_rank(s))):
            peca = board.piece_at(origem)
            destinos = []
            for lance in sorted(por_origem[origem], key=lambda m: (m.to_square, m.promotion or 0)):
                rotulo = chess.square_name(lance.to_square)
                if lance.promotion:
                    rotulo += f" ({PROMOCAO[chess.piece_symbol(lance.promotion)]})"
                destinos.append(f"[{rotulo}]({link_lance(repo, lance.uci())})")
            linhas.append(f"| {NOME_PECA[peca.symbol().upper()]} | **{chess.square_name(origem)}** | {' · '.join(destinos)} |")
        linhas.append("")
    if est["lances"]:
        linhas += ["<details>", "<summary>Últimos lances e quem mais jogou</summary>", "",
                   "| Lance | Jogada | Quem |", "| :-: | :-: | :-- |"]
        for item in reversed(est["lances"][-5:]):
            linhas.append(f"| {item['n']} | {item['san']} | [@{item['quem']}](https://github.com/{item['quem']}) |")
        linhas.append("")
        top = sorted(est["jogadores"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        linhas.append("Quem mais jogou: " + ", ".join(
            f"[@{q}](https://github.com/{q}) ({v})" for q, v in top) + ".")
        linhas += ["", "</details>", ""]
    if est["partidas"]:
        ult = est["partidas"][-1]
        linhas += [f"Partidas terminadas: {len(est['partidas'])}. A última acabou em {ult['resultado']} "
                   f"depois de {ult['lances']} lances.", ""]
    linhas += ["</div>", "", FIM]
    return "\n".join(linhas)


def escrever_readme(texto):
    atual = README.read_text(encoding="utf-8")
    padrao = re.compile(re.escape(INICIO) + r".*?" + re.escape(FIM), re.S)
    if not padrao.search(atual):
        raise SystemExit("Marcadores do xadrez não encontrados no README.")
    README.write_text(padrao.sub(lambda _: texto, atual), encoding="utf-8")


# ---------- jogada ----------

def jogar(titulo, quem, dono, est):
    """Aplica o pedido. Devolve (texto da resposta, mudou_algo)."""
    pedido = titulo.split("|", 1)[1].strip().lower() if "|" in titulo else ""
    board = chess.Board(est["fen"])

    if pedido == "novo":
        if not board.is_game_over() and quem.lower() != dono.lower():
            return ("A partida ainda está em andamento, então não dá para começar outra agora. "
                    "Que tal fazer um lance?"), False
        novo = estado_inicial()
        novo["partidas"] = est["partidas"]
        novo["jogadores"] = est["jogadores"]
        est.clear()
        est.update(novo)
        return "Partida nova começada. As brancas jogam primeiro. Boa sorte!", True

    if not re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", pedido):
        mostrar = re.sub(r"[^a-z0-9|]", "", pedido)[:12] or "vazio"
        return (f"Não entendi o lance `{mostrar}`. Use os links do perfil, "
                "que já vêm no formato certo, como `xadrez|e2e4`."), False

    if board.is_game_over():
        return ("Esta partida já terminou. Use o link do perfil para começar uma partida nova."), False

    lance = chess.Move.from_uci(pedido)
    if lance not in board.legal_moves:
        return (f"O lance `{pedido}` não é válido na posição atual. Pode ser que alguém tenha jogado "
                "antes de você. Volte ao perfil e escolha um dos lances da lista."), False

    san = board.san(lance)
    board.push(lance)
    est["fen"] = board.fen()
    est["lances"].append({"n": len(est["lances"]) + 1, "uci": pedido, "san": san, "quem": quem,
                          "quando": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    est["jogadores"][quem] = est["jogadores"].get(quem, 0) + 1
    fim = resultado(board)
    if fim:
        est["partidas"].append({"resultado": fim[0], "lances": len(est["lances"]),
                                "fim": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
        return f"Você jogou **{san}**. {fim[1]} Obrigado por jogar!", True
    vez = "brancas" if board.turn == chess.WHITE else "pretas"
    return f"Você jogou **{san}**. Agora é a vez das {vez}. Obrigado por jogar!", True


def redesenhar(est, repo):
    board = chess.Board(est["fen"])
    ultimo = chess.Move.from_uci(est["lances"][-1]["uci"]) if est["lances"] else None
    desenhar(board, ultimo)
    escrever_readme(secao(board, est, repo))


def main():
    repo = os.environ.get("REPO", "elijuniordd/elijuniordd")
    dono = os.environ.get("REPO_OWNER", repo.split("/")[0])
    titulo = os.environ.get("ISSUE_TITLE", "")
    quem = os.environ.get("ISSUE_USER", "")
    resposta_arq = os.environ.get("RESPOSTA")
    est = carregar()
    if titulo:
        texto, mudou = jogar(titulo, quem, dono, est)
    else:
        texto, mudou = "Tabuleiro redesenhado.", True
    if mudou:
        salvar(est)
        redesenhar(est, repo)
    if resposta_arq:
        Path(resposta_arq).write_text(texto + "\n", encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()
