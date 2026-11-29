"""Testes das regras do agente; as respostas do modelo são simuladas aqui."""
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError, HTTPError

import agente


DADOS = ["Ana Teste", "Fiat Uno", "(48) 99999-0000"]
CADASTRO = {"nome": "Ana Teste", "veiculo": "Fiat Uno", "telefone": "48999990000"}


class TestAgente(unittest.TestCase):
    def setUp(self):
        self.temporario = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporario.cleanup)
        self.arquivo = Path(self.temporario.name) / "agenda.txt"
        self.log = []

    def fluxo(self, entradas, respostas):
        entradas = iter(entradas)
        respostas = iter(respostas)
        with patch.object(agente, "ver_horarios_livres", wraps=agente.ver_horarios_livres) as ferramenta:
            codigo = agente.executar(lambda _: next(entradas), self.log.append,
                                     lambda _: next(respostas), self.arquivo)
        return codigo, ferramenta.call_count

    def test_T01_confirma_uma_vez(self):
        codigo, chamadas = self.fluxo(["Revisão às 14h", *DADOS, "S", "S"], ['{"horario":"14h"}'])
        self.assertEqual(codigo, 0)
        self.assertGreater(chamadas, 0)
        self.assertEqual(self.arquivo.read_text(encoding="utf-8").splitlines(),
                         ["Serviço: Revisão | Horário: 14h | Cliente: Ana Teste | Veículo: Fiat Uno"
                          " | Telefone: 48999990000 | Cliente confirmou: S | Confirmado: S"])
        self.assertIn("Status: Aguardando confirmação do cliente", " ".join(self.log))
        self.assertIn("Status: Aguardando aprovação da oficina", " ".join(self.log))
        self.assertEqual(agente.ler_ocupados(self.arquivo), {"14h"})

    def test_T02_indisponivel(self):
        self.fluxo(["às 12h", "às 10h", *DADOS, "N"], ['{"horario":"12h"}', '{"horario":"10h"}'])
        self.assertIn("Horários livres: 08h, 10h, 14h, 16h", self.log)
        self.assertFalse(self.arquivo.exists())

    def test_T03_cancela(self):
        self.arquivo.write_text("", encoding="utf-8")
        antes = self.arquivo.read_bytes()
        self.fluxo(["às 10h", *DADOS, "N"], ['{"horario":"10h"}'])
        self.assertEqual(self.arquivo.read_bytes(), antes)
        self.assertNotIn("APROVAÇÃO INTERNA DA OFICINA", " ".join(self.log))

    def test_T04_tres_tentativas(self):
        self.fluxo(["sem hora"] * 3, ['{"horario":null}'] * 3)
        self.assertIn("Limite de três tentativas", " ".join(self.log))
        self.assertFalse(self.arquivo.exists())

    def test_T05_saida_vazia(self):
        self.assertEqual(self.fluxo(["às 14h"], [""])[0], 1)
        self.assertFalse(self.arquivo.exists())

    def test_T06_malformada(self):
        for resposta in ['14h', '{"horario":"25h"}', '{"horario":14}', '[]',
                         '{"horario":"14h","salvar":true}',
                         '{"horario":"10h","horario":"14h"}']:
            with self.subTest(resposta=resposta):
                self.assertEqual(self.fluxo(["teste"], [resposta])[0], 1)
                self.assertFalse(self.arquivo.exists())

    def test_T07_extenso_quando_interpretado(self):
        self.fluxo(["duas da tarde", *DADOS, "S", "S"], ['{"horario":"14:00"}'])
        self.assertIn("14h", self.arquivo.read_text(encoding="utf-8"))

    @patch.dict("os.environ", {}, clear=True)
    def test_T08_falha_conexao(self):
        with patch("agente.request.urlopen", side_effect=URLError("segredo não deve vazar")):
            codigo = agente.executar(lambda _: "às 14h", self.log.append,
                                     agente.consultar_llm, self.arquivo)
        self.assertEqual(codigo, 1)
        self.assertIn("Verifique conexão", " ".join(self.log))
        self.assertNotIn("segredo", " ".join(self.log))
        self.assertFalse(self.arquivo.exists())

    def test_hora_textual_sem_sufixo(self):
        for hora in ["00", "08", "10", "14", "16", "23"]:
            with self.subTest(hora=hora):
                self.assertEqual(agente.extrair_horario(json.dumps({"horario": hora})), hora + "h")
        for hora in ["24", "25", "-1", "1400", "14 ou 16", 14]:
            with self.subTest(hora=hora):
                with self.assertRaises(agente.ErroLLM):
                    agente.extrair_horario(json.dumps({"horario": hora}))
        self.fluxo(["às 14h", *DADOS, "N"], ['{"horario":"14"}'])
        self.assertIn("Horário solicitado: 14h", " ".join(self.log))
        self.assertFalse(self.arquivo.exists())

    def test_T09_confirmacao_invalida(self):
        respostas = iter(["às 14h", *DADOS, "sim", "", "S", "sim", "", "N"])
        def entrada(_):
            self.assertFalse(self.arquivo.exists())
            return next(respostas)
        agente.executar(entrada, self.log.append, lambda _: '{"horario":"14h"}', self.arquivo)
        self.assertEqual(self.log.count("Resposta inválida. Digite somente S ou N."), 4)
        self.assertFalse(self.arquivo.exists())

    def test_T10_duplicado(self):
        self.fluxo(["às 14h", *DADOS, "S", "S"], ['{"horario":"14h"}'])
        antes = self.arquivo.read_bytes()
        self.fluxo(["às 14h"] * 3, ['{"horario":"14h"}'] * 3)
        self.assertEqual(self.arquivo.read_bytes(), antes)
        with self.assertRaises(agente.ErroArquivo):
            agente.salvar_agendamento("14h", "S", self.arquivo, confirmacao_cliente="S", **CADASTRO)

    def test_T11_erro_escrita(self):
        abrir_original = Path.open
        def abrir(caminho, mode="r", *args, **kwargs):
            if mode == "a+":
                raise PermissionError
            return abrir_original(caminho, mode, *args, **kwargs)
        with patch.object(Path, "open", new=abrir):
            self.fluxo(["às 14h", *DADOS, "S", "S"], ['{"horario":"14h"}'])
        self.assertNotIn("Agendamento confirmado e salvo.", self.log)
        self.assertIn("Não foi possível concluir a gravação", " ".join(self.log))

    @patch.dict("os.environ", {}, clear=True)
    def test_timeout_http_envelope_e_vazio(self):
        for falha in [socket.timeout(), URLError(socket.timeout()), HTTPError("url", 500, "segredo", {}, None)]:
            with self.subTest(falha=type(falha).__name__):
                with patch("agente.request.urlopen", side_effect=falha):
                    with self.assertRaises(agente.ErroLLM):
                        agente.consultar_llm("teste")
        for dados in [{}, {"message": {"content": ""}}, {"message": {"content": 14}}]:
            with patch("agente.request.urlopen") as chamada:
                chamada.return_value.__enter__.return_value.read.return_value = json.dumps(dados).encode()
                with self.assertRaises(agente.ErroLLM):
                    agente.consultar_llm("teste")

    @patch.dict("os.environ", {}, clear=True)
    def test_json_http_malformado(self):
        with patch("agente.request.urlopen") as chamada:
            chamada.return_value.__enter__.return_value.read.return_value = b'isto nao e JSON'
            with self.assertRaisesRegex(agente.ErroLLM, "malformada"):
                agente.consultar_llm("teste")

    def test_arquivo_corrompido(self):
        self.arquivo.write_text("registro desconhecido", encoding="utf-8")
        antes = self.arquivo.read_bytes()
        self.assertEqual(self.fluxo(["às 14h"], ['{"horario":"14h"}'])[0], 1)
        self.assertEqual(self.arquivo.read_bytes(), antes)

    def test_gravacao_sem_s_rejeitada(self):
        for cliente, oficina in [("S", "N"), ("N", "S"), ("", "S"), ("S", ""), ("sim", "S")]:
            with self.assertRaises(agente.ErroArquivo):
                agente.salvar_agendamento("14h", oficina, self.arquivo,
                                          confirmacao_cliente=cliente, **CADASTRO)
        self.assertFalse(self.arquivo.exists())

    def test_registro_sem_quebra_final_preservado(self):
        primeiro = "Serviço: Revisão | Horário: 08h | Confirmado: S"
        self.arquivo.write_text(primeiro, encoding="utf-8")
        agente.salvar_agendamento("14h", "S", self.arquivo, confirmacao_cliente="S", **CADASTRO)
        self.assertEqual(len(self.arquivo.read_text(encoding="utf-8").splitlines()), 2)
        self.assertEqual(agente.ler_ocupados(self.arquivo), {"08h", "14h"})

    def test_minutos_nao_arredondados(self):
        self.fluxo(["às 14:30"] * 3, ['{"horario":"14:30"}'] * 3)
        self.assertFalse(self.arquivo.exists())

    def test_oficina_recusa_apos_cliente_confirmar(self):
        self.fluxo(["às 10h", *DADOS, "S", "N"], ['{"horario":"10h"}'])
        self.assertFalse(self.arquivo.exists())
        self.assertIn("não aprovado pela oficina", " ".join(self.log))

    def test_pede_novamente_dados_invalidos(self):
        self.fluxo(["às 10h", "", "123", "Ana Teste", "|", "Fiat Uno",
                    "123", "telefone", "(48) 99999-0000", "S", "S"], ['{"horario":"10h"}'])
        self.assertEqual(sum(linha.startswith("Dado inválido:") for linha in self.log), 5)
        self.assertIn("Telefone: 48999990000", self.arquivo.read_text(encoding="utf-8"))

    def test_persistencia_rejeita_dados_invalidos(self):
        for campo, valor in [("nome", ""), ("nome", "Ana\nRegistro"), ("nome", "Ana|Outro"),
                             ("veiculo", ""), ("telefone", "123"), ("telefone", "00000000000")]:
            dados = {**CADASTRO, campo: valor}
            with self.subTest(campo=campo, valor=valor):
                with self.assertRaises(agente.ErroArquivo):
                    agente.salvar_agendamento("10h", "S", self.arquivo,
                                              confirmacao_cliente="S", **dados)
                self.assertFalse(self.arquivo.exists())

    def test_interrupcao_antes_da_aprovacao_nao_grava(self):
        for respostas in [["às 10h", *DADOS], ["às 10h", *DADOS, "S"]]:
            entradas = iter(respostas)
            def entrada(_):
                try:
                    return next(entradas)
                except StopIteration:
                    raise EOFError
            codigo = agente.executar(entrada, self.log.append,
                                     lambda _: '{"horario":"10h"}', self.arquivo)
            self.assertEqual(codigo, 1)
            self.assertFalse(self.arquivo.exists())

    def test_cadastro_nao_e_enviado_ao_llm_e_ordem_das_confirmacoes(self):
        entradas = iter(["às 10h", *DADOS, "S", "S"])
        perguntas = []
        def entrada(pergunta):
            self.assertFalse(self.arquivo.exists())
            if pergunta.startswith("Cliente,"):
                self.assertNotIn("APROVAÇÃO INTERNA DA OFICINA", " ".join(self.log))
            if pergunta.startswith("Atendente da Auto Fácil,"):
                self.assertIn("APROVAÇÃO INTERNA DA OFICINA", " ".join(self.log))
                self.assertIn("PEDIDO PARA ANÁLISE", " ".join(self.log))
                self.assertIn("Horário solicitado: 10h", self.log[-1])
                self.assertIn("Cliente: Ana Teste", self.log[-1])
            perguntas.append(pergunta)
            return next(entradas)
        with patch("agente.consultar_llm", return_value='{"horario":"10h"}') as llm:
            agente.executar(entrada, self.log.append, llm, self.arquivo)
        llm.assert_called_once_with("às 10h")
        self.assertTrue(perguntas[-2].startswith("Cliente,"))
        self.assertTrue(perguntas[-1].startswith("Atendente da Auto Fácil,"))

    def test_registro_antigo_continua_bloqueando_horario(self):
        antigo = "Serviço: Revisão | Horário: 14h | Confirmado: S\n"
        self.arquivo.write_text(antigo, encoding="utf-8")
        self.fluxo(["às 14h"] * 3, ['{"horario":"14h"}'] * 3)
        self.assertEqual(self.arquivo.read_text(encoding="utf-8"), antigo)

    @patch.dict("os.environ", {"OLLAMA_MODEL": "qwen2.5:1.5b"}, clear=True)
    def test_contrato_ollama_mock(self):
        with patch("agente.request.urlopen") as chamada:
            chamada.return_value.__enter__.return_value.read.return_value = b'{"message":{"content":"{\\"horario\\":\\"14h\\"}"}}'
            self.assertEqual(agente.consultar_llm("teste"), '{"horario":"14h"}')
            req = chamada.call_args.args[0]
            self.assertEqual(req.full_url, "http://localhost:11434/api/chat")
            corpo = json.loads(req.data)
            self.assertEqual(corpo["model"], "qwen2.5:1.5b")
            self.assertFalse(corpo["stream"])
            self.assertEqual(corpo["messages"][1]["content"], "teste")
            self.assertNotIn("Authorization", req.headers)


if __name__ == "__main__":
    unittest.main()
