# Validação da beta

Abra um PR, inclusive em rascunho, para testar uma branch. Cada atualização substitui a execução anterior do mesmo PR. A suíte também roda em pushes na main quando esta configuração estiver integrada. Uma beta sem PR não dispara a suíte por push.

O job validate compila, aplica Ruff e roda unittest uma vez com cobertura de linhas e ramificações. Consulte o resumo da execução e o artefato coverage.xml (14 dias). A medição é informativa, sem percentual mínimo. Processos filhos sem instrumentação podem ficar fora da contagem.

Para reproduzir localmente no Python 3.12, use um ambiente virtual e execute na raiz do repositório:

```sh
python -m pip install -r requirements.txt ruff 'coverage>=7.6,<8'
ruff check --select E9,F63,F7,F82 .
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
```

Mantenha os dados privados fora do repositório. O arquivo .gitignore não afeta arquivos já rastreados. A reprodução com os pesos privados fica separada da suíte pública. Consulte snapshot64.py e replay63.py.
