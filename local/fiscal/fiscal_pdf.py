"""A nota em HTML A4 com o diagnóstico, pronta para imprimir ou salvar em PDF (views/pdf/* e controllers/pdf.ts).

A tela imprime o documento num iframe oculto (srcdoc): por isso o estilo vai inteiro aqui dentro, com as fontes pelo
caminho do módulo. Tudo o que vem do XML ou do banco passa por esc(); a CSP do documento não deixa rodar script.
"""
from __future__ import annotations

import re

import fiscal_db
import fiscal_num
from fiscal_db import ApiError

NOT_FOUND = "Nota não encontrada."

# identidade do Piu Core no claro (docs/marca/identidade.html e o tema "claro"): é papel
_CSS = """@font-face{font-family:'Fiscal Bricolage';font-style:normal;font-weight:200 800;font-display:swap;src:url(/local/fiscal/fiscal-bricolage.woff2) format('woff2')}
@font-face{font-family:'Fiscal Inter';font-style:normal;font-weight:100 900;font-display:swap;src:url(/local/fiscal/fiscal-inter.woff2) format('woff2')}
:root{--tx:#0b0f14;--mu:#556476;--ln:#dce3ea;--sf:#f3f6f9;--ac:#0369a1;--ac-soft:#e1edf4;--bad:#be123c;--bad-soft:#f7e3e8;--warn:#a14d07;--warn-soft:#f4eae1;--ok:#047857;--ok-soft:#e1efeb;
--display:"Fiscal Bricolage",ui-sans-serif,system-ui,sans-serif;--body:"Fiscal Inter","Segoe UI",system-ui,sans-serif;--mono:"IBM Plex Mono",ui-monospace,Consolas,monospace}
@page{size:A4;margin:12mm}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
html,body{margin:0;background:#fff;color:var(--tx);font:400 8.5pt/1.35 var(--body)}
body{max-width:186mm;margin:0 auto}
@media screen{body{padding:12mm 0}}
.mono{font-family:var(--mono)}
.muted{color:var(--mu)}
.head{display:flex;align-items:center;gap:10px;padding-bottom:8px;border-bottom:2px solid var(--tx);margin-bottom:8px}
.mark{width:26px;height:26px;flex:none}
.head .brand{font:800 14pt/1 var(--display);color:var(--tx);letter-spacing:-.035em}
.head .brand em{font-style:normal;color:var(--ac)}
.head .doc{margin-left:auto;text-align:right}
.head .doc b{font:800 12pt/1.1 var(--display)}
.disclaimer{background:var(--ac-soft);color:var(--tx);border-radius:6px;padding:5px 8px;font-size:7.5pt;margin-bottom:8px}
h2{font:800 11pt/1.2 var(--display);margin:12px 0 6px;color:var(--tx)}
.block{margin-bottom:5px}
.bt{font:600 7pt/1 var(--body);text-transform:uppercase;letter-spacing:.06em;color:var(--mu);margin:6px 0 2px}
.grid{display:grid;border:1px solid var(--tx);border-radius:4px;overflow:hidden}
.grid .f{padding:2px 5px 3px;border-right:1px solid var(--ln);border-bottom:1px solid var(--ln);min-width:0}
.f small{display:block;font:400 6pt/1.3 var(--body);text-transform:uppercase;letter-spacing:.04em;color:var(--mu)}
.f span{display:block;font-size:8.5pt;overflow-wrap:anywhere}
.f.mono span{font-family:var(--mono);font-size:8pt}
.f.big span{font:800 10pt/1.2 var(--display)}
.span2{grid-column:span 2}.span3{grid-column:span 3}.span4{grid-column:span 4}
.g-top{grid-template-columns:1.8fr 1fr 1.7fr}
.g-top .emit{grid-row:span 2;padding:5px 6px}
.emit b{font:800 10pt/1.2 var(--display);display:block;margin-bottom:2px}
.g-op{grid-template-columns:2fr 1fr 1.2fr 1.2fr}
.g-dates{grid-template-columns:1fr 1fr 2fr}
.g-party{grid-template-columns:1.6fr 1fr 1fr 1fr}
.g-tax{grid-template-columns:repeat(7,1fr)}
.g-tax .f span,.g-items td.r{font-family:var(--mono)}
.tp{display:flex;align-items:center;gap:6px}
.tp em{font-style:normal;border:1px solid var(--tx);border-radius:3px;padding:0 5px;font:800 10pt var(--mono)}
table{width:100%;border-collapse:collapse;border:1px solid var(--tx);font-size:7pt}
th{font:600 6pt/1.2 var(--body);text-transform:uppercase;letter-spacing:.03em;color:var(--mu);text-align:left;padding:3px 3px;border-bottom:1px solid var(--tx);background:var(--sf)}
td{padding:3px 3px;border-bottom:1px solid var(--ln);vertical-align:top}
tr{break-inside:avoid}
td.r,th.r{text-align:right}td.c,th.c{text-align:center}
td.mono{font-size:6.8pt}
.addinfo{border:1px solid var(--tx);border-radius:4px;padding:4px 6px;font-size:7.5pt;white-space:pre-wrap;overflow-wrap:anywhere;min-height:14mm}
.diag{break-before:auto;margin-top:6px}
.summary{display:flex;align-items:center;gap:10px;border-radius:8px;padding:8px 10px;margin-bottom:8px;border:1px solid var(--ln)}
.summary.erro{background:var(--bad-soft)}.summary.atencao{background:var(--warn-soft)}.summary.ok{background:var(--ok-soft)}.summary.muted{background:var(--sf)}
.summary b{font:800 13pt/1.1 var(--display)}
.summary .counts{margin-left:auto;display:flex;gap:6px}
.tag{display:inline-block;border-radius:999px;padding:1px 7px;font:600 7pt/1.5 var(--body)}
.tag.erro{background:var(--bad);color:#fff}.tag.atencao{background:var(--warn);color:#fff}.tag.ok{background:var(--ok);color:#fff}
.finding{border:1px solid var(--ln);border-left:4px solid var(--mu);border-radius:6px;padding:6px 8px;margin-bottom:6px;break-inside:avoid}
.finding.erro{border-left-color:var(--bad)}.finding.atencao{border-left-color:var(--warn)}
.fh{display:flex;align-items:baseline;gap:6px;font-size:9pt}
.fh b{font:800 9.5pt/1.25 var(--display)}
.fh .code{margin-left:auto;font:400 6.5pt var(--mono);color:var(--mu)}
.cmp{display:flex;align-items:stretch;gap:6px;margin:5px 0}
.cmp>div:not(.arrow){flex:1;border-radius:5px;padding:3px 6px}
.cmp small{display:block;font-size:6pt;text-transform:uppercase;letter-spacing:.04em;color:var(--mu)}
.cmp span{font:600 8.5pt var(--mono);overflow-wrap:anywhere}
.cmp .is{background:var(--bad-soft)}.cmp .should{background:var(--ok-soft)}
.cmp .arrow{align-self:center;color:var(--mu)}
.story{margin:0;padding:0;list-style:none}
.story li{margin:2px 0}
.fix{margin-top:4px;background:var(--sf);border-radius:5px;padding:3px 6px;font:400 7.5pt var(--mono)}
.fix span{color:var(--ok);font-weight:600}
.base{margin:4px 0 0;font-size:7pt;color:var(--mu)}
.oks{columns:2;column-gap:14px;margin:0;padding:0;list-style:none}
.oks li{break-inside:avoid;padding:1px 0}
.oks li::before{content:"✓";color:var(--ok);font-weight:800;margin-right:5px}
.foot{margin-top:12px;padding-top:6px;border-top:1px solid var(--ln);font-size:7pt;color:var(--mu);display:flex;justify-content:space-between}
.cancel{color:var(--bad);font:800 9pt var(--display);text-transform:uppercase}"""

# o símbolo do Piu Core (#i-mark do index.html), na versão para fundo claro
_MARCA = ('<svg class="mark" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="12" fill="#151d27"/>'
          '<path d="M32 16 40 24 32 32 24 24Z" fill="#38bdf8"/><path d="M24 8 40 24 24 40 8 24ZM16 16 32 32M32 16 16 32"'
          ' fill="none" stroke="#f1f5f9" stroke-width="2.5" stroke-linejoin="round"/><g fill="#f1f5f9">'
          '<circle cx="16" cy="16" r="2.4"/><circle cx="32" cy="16" r="2.4"/><circle cx="16" cy="32" r="2.4"/>'
          '<circle cx="32" cy="32" r="2.4"/><circle cx="24" cy="24" r="2.4"/></g></svg>')

MOD_FRETE = {
    "0": "0 - Por conta do emitente", "1": "1 - Por conta do destinatário", "2": "2 - Por conta de terceiros",
    "3": "3 - Próprio, do remetente", "4": "4 - Próprio, do destinatário", "9": "9 - Sem frete"}
SEV_LABEL = {"erro": "Erro", "atencao": "Atenção", "a_verificar": "A verificar", "ok": "OK"}
ISS_TRIB = {"1": "Tributável", "2": "Imunidade", "3": "Exportação", "4": "Não incidência"}
ISS_RET = {"1": "Não retido", "2": "Retido pelo tomador", "3": "Retido pelo intermediário"}
OPC_SN = {"1": "Não optante", "2": "MEI", "3": "Simples (ME/EPP)"}
_MODELOS = {"57": "CT-e", "65": "NFC-e", "NFSE": "NFS-e"}
_SEM_INFO = '<span class="muted">Sem informações complementares.</span>'

_ESC = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})
_TPNF_RE = re.compile(r"<tpNF>([0-9])</tpNF>")
_CNPJ_RE = re.compile(r"([0-9]{2})([0-9]{3})([0-9]{3})([0-9]{4})([0-9]{2})")
_CPF_RE = re.compile(r"([0-9]{3})([0-9]{3})([0-9]{3})([0-9]{2})")
_CEP_RE = re.compile(r"([0-9]{5})([0-9]{3})")
_QUATRO_RE = re.compile(r"([0-9]{4})(?=[0-9])")


# ---------- formatação ----------

def esc(v) -> str:
    """Texto vindo do XML ou do banco, escapado para o HTML."""
    return "" if v is None else str(v).translate(_ESC)


def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _dec(v, maximo: int = 4) -> str:
    """Número com ao menos 2 casas; o que não veio (nulo no JSON da NFS-e) sai em branco."""
    return fiscal_num.fmt_number(v, 2, maximo) if _numero(v) else ""


def _brl(v) -> str:
    return fiscal_num.fmt_brl(v) if _numero(v) else ""


def _data_hora(ms) -> str:
    return ("%s %s" % (fiscal_num.date_br(ms), fiscal_num.time_br(ms))).strip()


def _doc(c: str) -> str:
    m = _CNPJ_RE.fullmatch(c)
    if m:
        return "%s.%s.%s/%s-%s" % m.groups()
    m = _CPF_RE.fullmatch(c)
    return "%s.%s.%s-%s" % m.groups() if m else c


def _cep(c: str) -> str:
    m = _CEP_RE.fullmatch(c)
    return "%s-%s" % m.groups() if m else c


def _opcao(tabela: dict, valor) -> str:
    return tabela.get(valor, "") if isinstance(valor, str) else ""


def _juntar(separador: str, *partes) -> str:
    return separador.join(p for p in partes if p)


# ---------- blocos ----------

def _box(rotulo: str, valor: str, classe: str = "") -> str:
    """`valor` já vem escapado."""
    return '<div class="f %s"><small>%s</small><span>%s</span></div>' % (classe, esc(rotulo), valor or "&nbsp;")


def _parte(titulo: str, d: dict, p: str) -> str:
    """Quadro de uma das partes; `p` é o prefixo das colunas (recipient)."""
    def v(campo):
        return d[p + campo]

    rua = _juntar(", ", v("Street"), v("Number")) + (" - %s" % v("Complement") if v("Complement") else "")
    return """
  <div class="block">
    <div class="bt">%s</div>
    <div class="grid g-party">
      %s
    </div>
  </div>""" % (esc(titulo), "\n      ".join((
        _box("Nome / razão social", esc(v("Name")), "span3"),
        _box("CNPJ / CPF", esc(_doc(v("Cnpj"))), "mono"),
        _box("Endereço", esc(rua), "span2"),
        _box("Bairro", esc(v("District"))),
        _box("CEP", esc(_cep(v("Cep"))), "mono"),
        _box("Município", esc(v("City")), "span2"),
        _box("UF", esc(v("Uf"))),
        _box("Inscrição estadual", esc(v("Ie")), "mono"))))


def _cartao(f: dict) -> str:
    sev = "atencao" if f["severity"] == "a_verificar" else esc(f["severity"])
    rotulo = SEV_LABEL.get(f["severity"]) or esc(f["severity"])
    item = '<span class="muted"> · item %s</span>' % esc(f["itemNumber"]) if f["itemNumber"] else ""
    historia = ["<li><b>%s:</b> %s</li>" % (nome, esc(f[campo])) if f[campo] else "" for nome, campo in (
        ("O que aconteceu", "what"), ("Por que importa", "why"), ("Como corrigir", "how"))]
    corrigir = '<div class="fix">Corrigir: <span>%s</span></div>' % esc(f["fixTag"]) if f["fixTag"] else ""
    base = ('<p class="base">Base: %s. Vigência pela data de emissão.</p>' % esc(f["legalBasis"])
            if f["legalBasis"] else "")
    return """
  <div class="finding %s">
    <div class="fh">
      <span class="tag %s">%s</span>
      <b>%s</b>%s
      <span class="code">%s</span>
    </div>
    <div class="cmp">
      <div class="is"><small>Está no XML</small><span>%s</span></div>
      <div class="arrow">→</div>
      <div class="should"><small>Deveria ser</small><span>%s</span></div>
    </div>
    <ul class="story">
      %s
    </ul>
    %s
    %s
  </div>""" % (sev, sev, rotulo, esc(f["title"]), item, esc(f["ruleCode"]), esc(f["observed"]), esc(f["expected"]),
               "\n      ".join(historia), corrigir, base)


def _secao_nfse(d: dict) -> str:
    """Prestador, tomador, serviço, ISS e retenções, no lugar do DANFE."""
    s = fiscal_db.safe_json(d["nfse"], {})
    if not isinstance(s, dict):
        s = {}
    g = s.get
    cidade = "%s/%s" % (d["emitterCity"], d["emitterUf"]) if d["emitterCity"] else ""
    endereco = _juntar(" - ", _juntar(", ", d["emitterStreet"], d["emitterNumber"]), d["emitterDistrict"], cidade)
    im = " · IM %s" % esc(g("providerIm")) if g("providerIm") else ""
    competencia = g("competence")
    if competencia and isinstance(competencia, str):
        competencia = "/".join(reversed(competencia.split("-")))
    else:
        competencia = fiscal_num.date_br(d["issuedAt"])
    aliquota = 0 if g("issRate") is None else g("issRate")
    retidos = sum(v for v in (g("retPis"), g("retCofins")) if _numero(v))
    servico = "\n    ".join((
        _box("Código nacional", esc(g("serviceCode")), "mono"),
        _box("Descrição", esc(g("description") or d["natOp"])),
        _box("Local de incidência do ISS", esc(g("incidenceCity") or g("incidenceCityCode"))),
        _box("Data de emissão", esc(_data_hora(d["issuedAt"])), "mono")))
    valores = "\n    ".join((
        _box("Valor do serviço", _dec(g("serviceValue"), 2)),
        _box("Descontos", _dec(g("discounts"), 2)),
        _box("Base de cálculo", _dec(g("issBase"), 2)),
        _box("Alíquota", fiscal_num.fmt_pct(aliquota) if _numero(aliquota) else ""),
        _box("ISS", _dec(g("issValue"), 2)),
        _box("Tributação", esc(_opcao(ISS_TRIB, g("issTributacao")))),
        _box("Retenção do ISS", esc(_opcao(ISS_RET, g("issRetention")))),
        _box("IRRF", _dec(g("retIrrf"), 2)),
        _box("CSLL", _dec(g("retCsll"), 2)),
        _box("PIS + COFINS retidos", _dec(retidos, 2)),
        _box("INSS (CP)", _dec(g("retCp"), 2)),
        _box("Total retido", _dec(g("retentionsTotal"), 2)),
        _box("Valor líquido", _brl(g("netValue")), "big span2")))
    return """<section>
  <div class="grid g-top">
    <div class="f emit">
      <small>Prestador do serviço</small>
      <b>%s</b>
      <div>%s</div>
      <div class="mono">CNPJ %s%s</div>
      <div>%s</div>
    </div>
    <div class="f"><small>Número da NFS-e</small><span class="mono" style="font-size:10pt;font-weight:600">Nº %s</span></div>
    <div class="f"><small>Competência</small><span class="mono">%s</span></div>
    <div class="f span2"><small>Chave de acesso</small><span class="mono" style="font-size:7.5pt">%s</span></div>
  </div>
  %s
  <div class="bt">Serviço</div>
  <div class="grid" style="grid-template-columns:1fr 3fr">
    %s
  </div>
  <div class="bt">ISS e valores</div>
  <div class="grid g-tax">
    %s
  </div>
  <div class="bt">Informações complementares</div>
  <div class="addinfo">%s</div>
</section>""" % (
        esc(d["emitterName"]), esc(endereco), esc(_doc(d["emitterCnpj"])), im,
        esc(_opcao(OPC_SN, g("simplesOption"))), esc(d["number"]), esc(competencia), esc(d["key"]),
        _parte("Tomador do serviço", d, "recipient"), servico, valores, esc(d["additionalInfo"]) or _SEM_INFO)


def _linha_item(i: dict) -> str:
    def opcional(campo):
        return esc("—" if i[campo] is None else i[campo])

    return """
    <tr>
      <td class="c">%s</td>
      <td><span class="mono muted">%s</span> %s</td>
      <td class="mono">%s</td>
      <td class="mono">%s</td>
      <td class="c">%s</td>
      <td class="r mono">%s</td>
      <td class="r mono">%s</td>
      <td class="r mono">%s</td>
      <td class="c mono">%s</td>
      <td class="c mono">%s</td>
      <td class="c mono">%s</td>
      <td class="r mono">%s</td>
      <td class="r mono">%s</td>
    </tr>""" % (esc(i["n"]), esc(i["code"]), esc(i["description"]), esc(i["ncm"]), esc(i["cfop"]), esc(i["unit"]),
                _dec(i["qty"]), _dec(i["unitValue"]), _dec(i["total"], 2), opcional("cstIcms"), opcional("cstIbsCbs"),
                opcional("cClassTrib"), _dec(i["vIbs"], 2), _dec(i["vCbs"], 2))


def _secao_danfe(d: dict, rotulo: str) -> str:
    achado = _TPNF_RE.search(d["xml"])
    tipo = achado.group(1) if achado else "1" if d["model"] == "57" else ""
    cfops = ", ".join(dict.fromkeys(i["cfop"] for i in d["items"] if i["cfop"]))
    endereco = _juntar(" - ", _juntar(", ", d["emitterStreet"], d["emitterNumber"]), d["emitterComplement"],
                       d["emitterDistrict"])
    cidade = _juntar(" · ", "%s/%s" % (d["emitterCity"], d["emitterUf"]) if d["emitterCity"] else "",
                     "CEP %s" % _cep(d["emitterCep"]) if d["emitterCep"] else "")
    ie = '<div class="mono">IE %s</div>' % esc(d["emitterIe"]) if d["emitterIe"] else ""
    frete = d["modFrete"]
    operacao = "\n    ".join((
        _box("Natureza da operação", esc(d["natOp"])),
        _box("CFOP", esc(cfops), "mono"),
        _box("Protocolo de autorização", esc(d["protocol"]), "mono"),
        _box("Data do protocolo", esc(_data_hora(d["protocolAt"])), "mono")))
    datas = "\n    ".join((
        _box("Data de emissão", esc("%s %s" % (fiscal_num.date_br(d["issuedAt"]),
                                               fiscal_num.time_br(d["issuedAt"]))), "mono"),
        _box("Data de saída / entrada", esc(_data_hora(d["exitAt"])), "mono"),
        _box("Modalidade do frete", esc(MOD_FRETE.get(frete, frete) if frete else ""))))
    impostos = "\n    ".join([_box(nome, _dec(d[campo], 2)) for nome, campo in (
        ("Base de cálculo ICMS", "vBc"), ("Valor do ICMS", "vIcms"), ("Valor do PIS", "vPis"),
        ("Valor da COFINS", "vCofins"), ("Valor do IBS", "vIbs"), ("Valor da CBS", "vCbs"),
        ("Valor do IPI", "vIpi"), ("Valor dos produtos", "vProd"), ("Frete", "vFrete"), ("Seguro", "vSeg"),
        ("Desconto", "vDesc"), ("Outras despesas", "vOutro"))]
        + [_box("Valor total da nota", _brl(d["total"]), "big span2")])
    return """<section>
  <div class="grid g-top">
    <div class="f emit">
      <small>Emitente</small>
      <b>%s</b>
      <div>%s</div>
      <div>%s</div>
      <div class="mono">CNPJ %s</div>
      %s
    </div>
    <div class="f">
      <small>%s</small>
      <div class="tp"><em>%s</em><span>0 - Entrada<br>1 - Saída</span></div>
    </div>
    <div class="f"><small>Número / série</small><span class="mono" style="font-size:10pt;font-weight:600">Nº %s · Série %s</span></div>
    <div class="f span2"><small>Chave de acesso</small><span class="mono" style="font-size:8pt;white-space:nowrap">%s</span></div>
  </div>
  <div class="grid g-op" style="margin-top:5px">
    %s
  </div>
  %s
  <div class="grid g-dates">
    %s
  </div>

  <div class="bt">Cálculo do imposto</div>
  <div class="grid g-tax">
    %s
  </div>

  <div class="bt">Dados dos produtos / serviços</div>
  <table class="g-items">
    <thead><tr>
      <th class="c">#</th><th>Código · descrição</th><th>NCM</th><th>CFOP</th><th class="c">Un</th><th class="r">Qtd</th><th class="r">V. unit</th><th class="r">V. total</th>
      <th class="c">CST ICMS</th><th class="c">CST IBS/CBS</th><th class="c">cClassTrib</th><th class="r">vIBS</th><th class="r">vCBS</th>
    </tr></thead>
    <tbody>%s</tbody>
  </table>

  <div class="bt">Dados adicionais</div>
  <div class="addinfo">%s</div>
</section>""" % (
        esc(d["emitterName"]), esc(endereco), esc(cidade), esc(_doc(d["emitterCnpj"])), ie, esc(rotulo),
        esc(tipo or "—"), esc(d["number"]), esc(d["series"]), esc(_QUATRO_RE.sub(r"\1 ", d["key"])), operacao,
        _parte("Destinatário / remetente", d, "recipient"), datas, impostos,
        "".join(map(_linha_item, d["items"])), esc(d["additionalInfo"]) or _SEM_INFO)


# ---------- documento ----------

def render_note_html(carregada: dict, now_ms=None) -> str:
    """HTML completo (A4) de uma nota carregada (fiscal_notas.load_note) com o diagnóstico."""
    d, checks = carregada["doc"], carregada["checks"]
    agora = fiscal_db.now_ms() if now_ms is None else now_ms
    rotulo = _MODELOS.get(d["model"], "NF-e")
    problemas = [c for c in checks if c["severity"] != "ok"]
    oks = [c for c in checks if c["severity"] == "ok"]
    erros = sum(c["severity"] == "erro" for c in checks)
    atencao = sum(c["severity"] in ("atencao", "a_verificar") for c in checks)
    if d["cancelled"]:
        classe, dica, titulo = "muted", "Nota cancelada na SEFAZ, fora da apuração.", "Cancelada"
    else:
        titulo = "%d de %d verificações ok" % (len(oks), len(checks))
        if erros:
            classe, dica = "erro", "Corrija os erros antes de escriturar."
        elif atencao:
            classe, dica = "atencao", "Sem erros. Vale revisar os pontos de atenção."
        else:
            classe, dica = "ok", "Nota pronta para escriturar."
    contagem = (
        '<span class="tag erro">%d %s</span>' % (erros, "erro" if erros == 1 else "erros") if erros else "",
        '<span class="tag atencao">%d atenção</span>' % atencao if atencao else "",
        '<span class="tag ok">%d ok</span>' % len(oks))
    conformes = ('<div class="bt">Verificações conformes</div><ul class="oks">%s</ul>'
                 % "".join("<li>%s</li>" % esc(o["title"]) for o in oks)) if oks else ""
    return """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; font-src 'self'; img-src data:; base-uri 'none'; form-action 'none'">
<title>%s</title>
<style>
%s
</style>
</head>
<body>
<header class="head">
  %s
  <div class="brand">Cut<em>Flow</em> Fiscal</div>
  <div class="doc"><b>%s %s</b><div class="muted">Série %s · %s%s</div></div>
</header>
<div class="disclaimer">Documento auxiliar gerado pelo Piu Core Fiscal, não substitui o %s oficial.</div>

%s

<section class="diag">
  <h2>Diagnóstico Piu Core Fiscal</h2>
  <div class="summary %s">
    <div><b>%s</b><div class="muted">%s</div></div>
    <div class="counts">
      %s
    </div>
  </div>
  %s
  %s
</section>

<footer class="foot">
  <span>Gerado pelo Piu Core Fiscal em %s às %s</span>
  <span class="mono">%s</span>
</footer>
</body>
</html>""" % (
        esc("%s %s - Piu Core Fiscal" % (rotulo, d["number"])), _CSS, _MARCA,
        esc(rotulo), esc(d["number"]), esc(d["series"]), esc(fiscal_num.date_br(d["issuedAt"])),
        ' · <span class="cancel">Cancelada</span>' if d["cancelled"] else "",
        "DANFSe" if d["model"] == "NFSE" else "DANFE",
        _secao_nfse(d) if d["model"] == "NFSE" else _secao_danfe(d, rotulo),
        classe, titulo, esc(dica), "\n      ".join(contagem), "".join(map(_cartao, problemas)), conformes,
        esc(fiscal_num.date_br(agora)), esc(fiscal_num.time_br(agora)[:5]), esc(d["key"]))


# ---------- rota ----------

def note_html(req) -> dict:
    """GET notes/:id/pdf.html: o documento para a tela imprimir."""
    import fiscal_notas   # só quando pedido

    carregada = fiscal_notas.load_note(req.db, req.params["id"])
    if carregada is None:
        raise ApiError(404, NOT_FOUND)
    return {"html": render_note_html(carregada)}
