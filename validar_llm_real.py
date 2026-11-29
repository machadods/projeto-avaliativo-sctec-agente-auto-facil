"""Teste com Ollama local, sem respostas simuladas e sem gravar reservas."""
import json
import os
import time

import agente


def main():
    casos = [("Quero agendar uma revisão às 14h.", "14h"),
             ("Tem horário às duas da tarde?", "14h"),
             ("Preciso levar meu carro às 10:00.", "10h"),
             ("Quero fazer uma revisão amanhã às 16 horas.", "16h"),
             ("Quero às duas", None), ("Às 10h ou às 14h", None),
             ("Quero uma revisão", None), ("Às 14:30", "14:30")]
    for entrada, esperado in casos:
        inicio = time.perf_counter()
        registro = {"provedor": "ollama", "modelo": os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b"),
                    "entrada": entrada, "esperado": esperado}
        try:
            registro["saida_real"] = agente.consultar_llm(entrada)
            registro["interpretado"] = agente.extrair_horario(registro["saida_real"])
            registro["acerto"] = registro["interpretado"] == esperado
        except agente.ErroLLM as exc:
            registro["falha_tecnica"] = str(exc)
        registro["latencia_s"] = round(time.perf_counter() - inicio, 3)
        print(json.dumps(registro, ensure_ascii=False), flush=True)
        if "falha_tecnica" in registro:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
