"""Validação e regras puras do Inventário: limites dos dois lados e entradas ruins. Esperados escritos à mão."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import inventario_calc as c  # noqa: E402

LOCAIS = {"corte", "pintura"}


def linha(**mais):
    return {"nome": "Serra", "cat": "Máquina", "local": "corte", "cond": "novo", "valor": 150000, **mais}


class Base(unittest.TestCase):
    def recusa(self, fn, *args, trecho=None):
        with self.assertRaises(c.ApiError) as e:
            fn(*args)
        self.assertEqual(e.exception.status, 400)
        if trecho:
            self.assertIn(trecho, str(e.exception))


class TextoTests(Base):
    def test_apara_e_aceita_o_limite(self):
        self.assertEqual(c.texto("  abc  ", "X", 3), "abc")
        self.assertEqual(c.texto(None, "X", 3), "")
        self.assertEqual(c.texto("", "X", 3), "")

    def test_recusa(self):
        self.recusa(c.texto, "abcd", "Campo", 3, trecho="Campo")
        for ruim in (7, True, ["a"], {"a": 1}):
            self.recusa(c.texto, ruim, "Campo", 10)
        self.recusa(c.texto, "a\nb", "Campo", 10)
        self.recusa(c.texto, "a\x00b", "Campo", 10)

    def test_obrigatorio(self):
        for vazio in (None, "", "   "):
            self.recusa(c.texto, vazio, "Nome", 10, True, trecho="Nome")
        self.assertEqual(c.texto("a", "Nome", 10, True), "a")

    def test_varias_linhas_so_quando_pedido(self):
        self.assertEqual(c.texto("a\r\nb\tc", "X", 10, multilinha=True), "a\nb\tc")
        self.recusa(c.texto, "a\x07b", "X", 10, False, True)


class DataTests(Base):
    def test_vazia_e_valida(self):
        self.assertEqual(c.data_iso(None, "D"), "")
        self.assertEqual(c.data_iso("", "D"), "")
        self.assertEqual(c.data_iso("2024-02-29", "D"), "2024-02-29")
        self.assertEqual(c.data_iso("1950-01-01", "D"), "1950-01-01")
        self.assertEqual(c.data_iso("2100-12-31", "D"), "2100-12-31")

    def test_recusa(self):
        for ruim in ("2023-02-29", "29/02/2024", "20240229", "2024-2-9", "1949-12-31", "2101-01-01", 20240101, True):
            self.recusa(c.data_iso, ruim, "Data", trecho="Data")


class ValorTests(Base):
    def test_centavos(self):
        self.assertEqual(c.centavos(0), 0)
        self.assertEqual(c.centavos(129090), 129090)
        self.assertEqual(c.centavos(100_000_000_000), 100_000_000_000)

    def test_recusa(self):
        for ruim in (-1, 100_000_000_001, 1.5, 10.0, float("nan"), float("inf"), True, False, "100", None):
            self.recusa(c.centavos, ruim, trecho="Valor")


class CodigoTests(Base):
    def test_normaliza(self):
        self.assertEqual(c.codigo(" pm-0007 "), "PM-0007")
        self.assertEqual(c.codigo("A/1.b_2"), "A/1.B_2")
        self.assertEqual(c.codigo("X" * 20), "X" * 20)

    def test_recusa(self):
        for ruim in ("", "  ", None, "X" * 21, "-A", "A B", "A;B", "=1+1", "Ç1", 7):
            self.recusa(c.codigo, ruim, trecho="ódigo")

    def test_proximo(self):
        self.assertEqual(c.proximo_codigo([]), "PM-0001")
        self.assertEqual(c.proximo_codigo([{"cod": "PM-0002"}, {"cod": "PM-0010"}, {"cod": "PM-0003"}]), "PM-0011")
        # código de plaqueta antiga não entra na sequência
        self.assertEqual(c.proximo_codigo([{"cod": "PAT-999"}, {"cod": "XPM-0050"}, {"cod": "PM-0004B"}]), "PM-0001")
        self.assertEqual(c.proximo_codigo([{"cod": "PM-9999"}]), "PM-10000")


class CamposTests(Base):
    def test_minimo_preenche_o_resto(self):
        self.assertEqual(c.campos(linha(), LOCAIS), {
            "nome": "Serra", "cat": "Máquina", "marca": "", "modelo": "", "serie": "", "desc": "", "local": "corte",
            "pos": "", "resp": "", "cond": "novo", "data": "", "valor": 150000, "forn": "", "nf": "", "gar": "",
            "sit": "uso", "qtd": 1})

    def test_completo(self):
        out = c.campos(linha(marca="M", modelo="Mo", serie="S1", desc="a\nb", pos="P", resp="R", cond="usado",
                             data="2020-01-02", forn="F", nf="12", gar="2021-01-02", sit="parado"), LOCAIS)
        self.assertEqual((out["marca"], out["modelo"], out["serie"], out["desc"], out["pos"], out["resp"]),
                         ("M", "Mo", "S1", "a\nb", "P", "R"))
        self.assertEqual((out["cond"], out["data"], out["forn"], out["nf"], out["gar"], out["sit"]),
                         ("usado", "2020-01-02", "F", "12", "2021-01-02", "parado"))

    def test_ignora_campos_que_a_tela_nao_manda(self):
        out = c.campos(linha(id="x", _rv=9, hist=[1], fotos=[1], docs=[1], cod="PM-1"), LOCAIS)
        for k in ("id", "_rv", "hist", "fotos", "docs", "cod"):
            self.assertNotIn(k, out)

    def test_obrigatorios_e_listas(self):
        for k in ("nome", "cat", "local", "cond", "valor"):
            row = linha()
            del row[k]
            self.recusa(c.campos, row, LOCAIS)
        self.recusa(c.campos, linha(cat="Foguete"), LOCAIS, trecho="ategoria")
        self.recusa(c.campos, linha(local="nenhum"), LOCAIS, trecho="ocal")
        self.recusa(c.campos, linha(local=["corte"]), LOCAIS, trecho="ocal")
        self.recusa(c.campos, linha(cond="semi"), LOCAIS)
        self.recusa(c.campos, linha(sit="vendido"), LOCAIS, trecho="itua")
        self.recusa(c.campos, linha(sit="venda"), LOCAIS, trecho="itua")

    def test_baixa_nao_entra_pelo_cadastro(self):
        self.recusa(c.campos, linha(sit="baixado"), LOCAIS, trecho="itua")

    def test_limite_de_cada_texto(self):
        for k, n in (("nome", 120), ("marca", 60), ("modelo", 60), ("serie", 60), ("desc", 1000), ("pos", 60),
                     ("resp", 60), ("forn", 80), ("nf", 20)):
            self.assertEqual(c.campos(linha(**{k: "a" * n}), LOCAIS)[k], "a" * n, k)
            self.recusa(c.campos, linha(**{k: "a" * (n + 1)}), LOCAIS)


class QuantidadeTests(Base):
    def test_faixa(self):
        self.assertEqual((c.quantidade(None), c.quantidade(1), c.quantidade(9999)), (1, 1, 9999))
        for ruim in (0, -1, 10000, 1.5, 2.0, True, "3", ""):
            self.recusa(c.quantidade, ruim, trecho="Quantidade")

    def test_vale_para_itens_e_ti_e_nao_para_computador(self):
        self.assertEqual(c.campos(linha(qtd=6), LOCAIS)["qtd"], 6)
        self.assertEqual(c.campos(linha(cat="Fonte", qtd=3), LOCAIS, "ti")["qtd"], 3)
        self.assertEqual(c.campos(linha(cat="Desktop", qtd=3), LOCAIS, "pc")["qtd"], 1)


class AreaTests(Base):
    TODOS = ("tela", "conexao", "tecnologia", "portas", "potencia", "cap", "comp", "espec", "imei", "so", "disco",
             "programas", "host", "ip", "mac", "remoto")

    def cheio(self, **mais):
        return linha(**{k: "v" for k in self.TODOS}, **mais)

    def preenchidos(self, out):
        return {k for k in self.TODOS if out[k]}

    def test_item_da_fabrica_nao_ganha_campos_de_ti(self):
        out = c.campos(self.cheio(), LOCAIS)
        self.assertEqual([k for k in self.TODOS if k in out], [])

    def test_cada_tipo_de_ti_guarda_so_o_que_e_dele(self):
        rede = {"host", "ip", "mac"}
        esperado = {
            "Monitor": {"tela", "conexao"}, "Impressora": {"tecnologia", "conexao"} | rede,
            "Rede": {"portas", "espec"} | rede, "Nobreak": {"potencia"}, "HD / SSD": {"tecnologia", "cap"},
            "Processador": {"espec"}, "Placa-mãe": {"espec"}, "Memória RAM": {"espec"}, "Placa de vídeo": {"espec"},
            "Fonte": {"espec"}, "Outra peça": {"espec"}, "Cabo / Adaptador": {"conexao", "comp"},
            "Periférico": {"conexao", "espec"}, "Celular / Tablet": {"so", "disco", "imei"}, "Outro": {"espec"}}
        self.assertEqual(set(c.TIPOS_TI), set(esperado))
        for tipo, campos in esperado.items():
            self.assertEqual(self.preenchidos(c.campos(self.cheio(cat=tipo), LOCAIS, "ti")), campos, tipo)

    def test_computador(self):
        for tipo in ("Desktop", "Notebook", "Servidor", "All-in-one"):
            out = c.campos(self.cheio(cat=tipo), LOCAIS, "pc")
            self.assertEqual(self.preenchidos(out), {"so", "programas", "host", "ip", "mac", "remoto"})

    def test_tipo_de_uma_area_nao_vale_na_outra(self):
        self.recusa(c.campos, linha(cat="Desktop"), LOCAIS, "ti", trecho="tipo")
        self.recusa(c.campos, linha(cat="Monitor"), LOCAIS, "pc", trecho="tipo")
        self.recusa(c.campos, linha(cat="Monitor"), LOCAIS, trecho="categoria")

    def test_limite_dos_campos_proprios(self):
        casos = (("Monitor", "tela", 40), ("Monitor", "conexao", 60), ("HD / SSD", "tecnologia", 60),
                 ("Rede", "portas", 20), ("Nobreak", "potencia", 40), ("HD / SSD", "cap", 40),
                 ("Cabo / Adaptador", "comp", 40), ("Fonte", "espec", 80), ("Celular / Tablet", "imei", 20),
                 ("Celular / Tablet", "so", 60), ("Celular / Tablet", "disco", 60), ("Rede", "host", 63),
                 ("Rede", "ip", 45), ("Rede", "mac", 17))
        for tipo, k, n in casos:
            self.assertEqual(c.campos(linha(cat=tipo, **{k: "a" * n}), LOCAIS, "ti")[k], "a" * n, k)
            self.recusa(c.campos, linha(cat=tipo, **{k: "a" * (n + 1)}), LOCAIS, "ti")
        for k, n in (("programas", 200), ("remoto", 40)):
            self.assertEqual(c.campos(linha(cat="Desktop", **{k: "a" * n}), LOCAIS, "pc")[k], "a" * n, k)
            self.recusa(c.campos, linha(cat="Desktop", **{k: "a" * (n + 1)}), LOCAIS, "pc")

    def test_sequencia_de_cada_area(self):
        itens = [{"cod": "PM-0007"}, {"cod": "TI-0002"}, {"cod": "PC-0030"}]
        self.assertEqual([c.proximo_codigo(itens, a) for a in ("geral", "ti", "pc")],
                         ["PM-0008", "TI-0003", "PC-0031"])


class VendaTests(Base):
    def test_completa_e_minima(self):
        self.assertEqual(c.venda({"valor": 120000}), ({"valor": 120000, "comprador": "", "data": ""}, False))
        self.assertEqual(c.venda({"valor": 0, "comprador": " Rui ", "data": "2026-11-05", "vendida": True}),
                         ({"valor": 0, "comprador": "Rui", "data": "2026-11-05"}, True))

    def test_recusa(self):
        for ruim in (None, [], "x"):
            self.recusa(c.venda, ruim, trecho="dados da venda")
        for ruim in ({}, {"valor": -1}, {"valor": "10"}):
            self.recusa(c.venda, ruim, trecho="Valor de venda")
        self.recusa(c.venda, {"valor": 1, "vendida": "sim"}, trecho="venda")
        self.recusa(c.venda, {"valor": 1, "comprador": "a" * 61}, trecho="Comprador")
        self.recusa(c.venda, {"valor": 1, "data": "ontem"}, trecho="Data da venda")


class TabelasTests(unittest.TestCase):
    """A tela e os dados gravados dependem destes nomes: mudar um é mudar o contrato."""

    def test_posicoes(self):
        self.assertEqual(c.SLOTS, {
            "cpu": ("Processador", "Processador"), "placa": ("Placa-mãe", "Placa-mãe"),
            "ram1": ("Memória 1", "Memória RAM"), "ram2": ("Memória 2", "Memória RAM"),
            "video": ("Placa de vídeo", "Placa de vídeo"), "fonte": ("Fonte", "Fonte"),
            "disco1": ("Disco principal", "HD / SSD"), "disco2": ("Segundo disco", "HD / SSD")})

    def test_atributos(self):
        self.assertEqual(c.ATRIBUTOS, {
            "tela": ("Tamanho da tela", 40), "conexao": ("Conexão", 60), "tecnologia": ("Tecnologia", 60),
            "portas": ("Portas", 20), "potencia": ("Potência", 40), "cap": ("Capacidade", 40),
            "comp": ("Comprimento", 40), "espec": ("Especificação", 80), "imei": ("IMEI", 20),
            "so": ("Sistema operacional", 60), "disco": ("Armazenamento", 60),
            "programas": ("Programas principais", 200), "host": ("Nome na rede", 63), "ip": ("IP", 45),
            "mac": ("MAC", 17), "remoto": ("Código de acesso remoto", 40)})

    def test_estoque_e_destinos(self):
        self.assertEqual(c.ESTOQUE, ("novo", "usado"))
        self.assertEqual(c.DESTINOS, {"estoque": "Estoque do TI", "aguarda": "Aguardando manutenção",
                                      "venda": "Venda", "lixo": "Lixo / descarte"})


class CategoriasTests(unittest.TestCase):
    def test_listas_fixas(self):
        self.assertEqual(c.CATEGORIAS, ("Máquina", "Ferramenta elétrica", "Medição", "Informática", "Movimentação",
                                        "Mobiliário técnico", "Outro"))
        self.assertEqual(c.LOCAIS_PADRAO, ("Corte", "Usinagem", "Montagem", "Pintura", "Expedição", "Almoxarifado",
                                           "Escritório"))


class MensagensTests(Base):
    """A pessoa lê estas frases na tela: cada recusa diz o que corrigir, com o nome do campo."""

    def frase(self, esperado, fn, *args):
        with self.assertRaises(c.ApiError) as e:
            fn(*args)
        self.assertEqual(str(e.exception), esperado)

    def test_frases_das_validacoes(self):
        self.frase("Campo inválido.", c.texto, 7, "Campo", 10)
        self.frase("Campo tem caracteres inválidos.", c.texto, "a\x00", "Campo", 10)
        self.frase("Campo passa de 3 caracteres.", c.texto, "abcd", "Campo", 3)
        self.frase("Preencha o campo Campo.", c.texto, "", "Campo", 3, True)
        self.frase("Data inválida.", c.data_iso, "ontem", "Data")
        self.frase("Valor pago inválido.", c.centavos, -1)
        self.frase("Código inválido: até 20 letras (sem acento), números, ponto, traço, barra ou _.", c.codigo, " ")
        self.frase("Escolha o local.", c.local, "x", LOCAIS)

    def test_frase_de_cada_campo_do_item(self):
        for esperado, mais in (("Preencha o campo Nome.", {"nome": ""}), ("Escolha a categoria.", {"cat": "x"}),
                               ("Diga se foi comprado novo ou usado.", {"cond": "x"}),
                               ("Marca passa de 60 caracteres.", {"marca": "a" * 61}),
                               ("Modelo passa de 60 caracteres.", {"modelo": "a" * 61}),
                               ("Nº de série passa de 60 caracteres.", {"serie": "a" * 61}),
                               ("Posição passa de 60 caracteres.", {"pos": "a" * 61}),
                               ("Responsável passa de 60 caracteres.", {"resp": "a" * 61}),
                               ("Fornecedor passa de 80 caracteres.", {"forn": "a" * 81}),
                               ("Nota fiscal passa de 20 caracteres.", {"nf": "a" * 21}),
                               ("Descrição passa de 1000 caracteres.", {"desc": "a" * 1001}),
                               ("Data da compra inválida.", {"data": "x"}), ("Data da garantia inválida.", {"gar": "x"}),
                               ("Situação inválida.", {"sit": "baixado"})):
            self.frase(esperado, c.campos, linha(**mais), LOCAIS)

    def test_situacoes_aceitas_e_seus_nomes(self):
        for sit in ("novo", "uso", "usado", "aguarda", "manut", "parado", "lixo"):
            self.assertEqual(c.campos(linha(sit=sit), LOCAIS)["sit"], sit)
        self.assertEqual(c.SITUACOES, {
            "novo": "Novo", "uso": "Em uso", "usado": "Usado (em estoque)", "aguarda": "Aguardando manutenção",
            "manut": "Em manutenção", "parado": "Parado", "venda": "À venda", "vendido": "Vendido",
            "lixo": "Lixo / descarte", "baixado": "Baixado"})


if __name__ == "__main__":
    unittest.main()
