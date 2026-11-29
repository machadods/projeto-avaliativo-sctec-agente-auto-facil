# Auto Fácil — Agendamento de revisões

Projeto avaliativo do curso **SCTEC Aperfeiçoar — Agentes de IA**. O agente atende pelo terminal, interpreta o horário com um LLM local e registra a revisão somente após a confirmação do cliente e a aprovação da oficina.

## Instalação e execução

1. Instale o [Python 3.10 ou superior](https://www.python.org/downloads/windows/) e marque **Add Python to PATH** no instalador.
2. Instale o [Ollama para Windows](https://ollama.com/download/windows) e mantenha o aplicativo aberto. Se o serviço não estiver ativo, execute `ollama serve` em outro terminal.
3. No terminal do VS Code, dentro da pasta do projeto, execute:

```powershell
# Necessário apenas se o modelo ainda não foi baixado:
ollama pull qwen2.5:1.5b

# Iniciar o atendimento:
python -X utf8 agente.py
```

O código usa somente a biblioteca padrão do Python, sem dependências pip. A comunicação com o Ollama é feita por HTTP local. O modelo [Qwen 2.5 1.5B](https://ollama.com/library/qwen2.5:1.5b) tem licença Apache 2.0. Após instalar e baixar o modelo, a inferência funciona localmente, sem chave de API.

Opcionalmente, configure `$env:OLLAMA_MODEL = 'qwen2.5:1.5b'` e `$env:LLM_TIMEOUT = '60'`. O arquivo `.env.example` é apenas uma referência: não é carregado automaticamente.

## Funcionamento

Consulte o [desenho do fluxo](docs/fluxograma.png).

O LLM interpreta o horário. A ferramenta `ver_horarios_livres()` fornece **08h, 10h, 14h e 16h**, e o Python filtra as reservas existentes. Pedidos sem horário identificado ou indisponíveis consomem uma das **três tentativas**. Falhas técnicas interrompem o atendimento com uma mensagem de erro.

Com o horário disponível, são solicitados nome, veículo e telefone com DDD, de 10 ou 11 dígitos. O cliente confere o resumo e responde S/N. Depois, na seção interna, o atendente aprova ou recusa. **Somente dois S autorizam a gravação**; qualquer N cancela, e respostas inválidas repetem a pergunta.

Os dados ficam em `agendamentos.txt`, criado ao salvar a primeira reserva, caso ainda não exista. Esse arquivo é ignorado pelo Git. O terminal simula os dois papéis, sem autenticação separada.

## Testes e evidências

```powershell
# Regras do programa, com respostas simuladas do LLM:
python -X utf8 -m unittest test_agente -v

# Interpretação com Ollama real, sem gravar agendamentos:
python -X utf8 validar_llm_real.py
```

Os **25 testes automatizados passaram**. As capturas de execução demonstram [confirmação com S](docs/teste-1-confirmado.png), [horário inexistente](docs/teste-2-indisponivel.png) e [cancelamento com N e arquivo inalterado](docs/teste-3-cancelado.png). A bateria completa de oito entradas do roteiro com LLM real ainda não foi concluída. Testes simulados não substituem essa validação.

## Três limitações

- A agenda não separa datas: mencionar “amanhã” reserva somente o horário.
- O modelo pode interpretar incorretamente; o resumo precisa ser conferido.
- O arquivo suporta uma execução por vez, sem controle de concorrência. Após falha de escrita, confira o arquivo antes de repetir.
