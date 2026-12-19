# Comandos

Oito comandos. Todos aceitam um caminho opcional e devolvem o código de
saída da ferramenta por baixo.

| Comando | Roda |
| --- | --- |
| `lint` | `ruff check` |
| `fix` | `ruff check --fix-only`, `ruff format`, encurta comentário/string longos e um `ruff check` final que explica o que sobrou |
| `format` | `ruff format` (escreve) |
| `fmt-check` | `ruff format --check` (só leitura) |
| `type` | `mypy` |
| `test` | `pytest` |
| `check` | os quatro acima, em ordem, parando na primeira falha (uma CLI que monta o gate pode [acrescentar passos](library.md#acrescentar-passos-ao-check) entre o `mypy` e o `pytest`, e `--rule` / `--strict` [vão para esses passos](library.md#opcoes-para-o-passo-rule-e-strict)) |
| `pr-prompt` | monta o prompt da descrição do PR — [página própria](pr-prompt.md) |

!!! tip "`tc` é a forma curta"
    O pacote instala `tempest-cli` e `tc` apontando para o mesmo
    programa. Os exemplos usam o nome longo; `tc check`, `tc fix` e
    `tc type -s strict` funcionam igual.

## O gate completo

```bash
tempest-cli check              # o projeto todo
tempest-cli check src/         # só um caminho
tempest-cli check -s strict    # com rigor de tipagem elevado nesta execução
```

A ordem é deliberada: **lint → formatação → tipos → testes**. O que falha
mais rápido e é mais barato de corrigir vem primeiro, e a execução para
na primeira falha — não adianta rodar a suíte inteira se o import está
desordenado.

## Corrigindo o que dá para corrigir

```bash
tempest-cli fix                # autofixes seguros + formatação
tempest-cli fix --unsafe       # inclui os autofixes de risco do ruff
```

O `fix` faz quatro passadas:

1. `ruff check --fix-only` — ordena e deduplica imports, remove imports
   não usados, normaliza aspas.
2. `ruff format` — indentação, comprimento de linha, linhas em branco.
3. Encurta as linhas longas que o formatador não quebra, quando dá para
   fazer isso sem mudar o programa: comentários, strings e docstrings
   (veja abaixo). Na mesma passada, põe o `-> None` que falta num
   `__init__` (ANN204).
4. `ruff check` — o relatório do que sobrou, já sobre o arquivo final.

O código de saída é o da última passada: sobrou violação, o `fix` sai
com erro e o CI falha.

!!! warning "`--unsafe` muda comportamento"
    Os autofixes "unsafe" do ruff são os que podem alterar semântica.
    Ficam desligados por padrão. Ligou? Leia o `git diff` antes de
    commitar.

### E501 que o `ruff format` não resolve

Às vezes o `fix` termina assim, mesmo com o `line-length` certo no
`pyproject.toml`:

```python
class AloController:
    def template(self, kind: str) -> str:
        match kind:
            case "waiting":
                user_template = notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING
                return user_template
        return ""
```

```text
E501 Line too long (94 > 79)
  --> controller.py:5:80
```

Não é configuração errada — o `fix` não passa `line-length` nenhum ao
ruff, o valor do projeto já vale. É limite do formatador: ele **não
divide um nome pontuado** (`a.b.C`), e o parêntese que você pôs em volta
(`x = (\n    a.b.C\n)`) some, porque não faz a linha caber. 🤷

#### O que o `fix` encurta sozinho

Dois desses casos têm uma única resposta certa, e o `fix` aplica:

- **comentário** é quebrado no limite; comentário no fim da linha sobe
  para cima do código que ele comenta;
- **string** é partida nos espaços em pedaços concatenados entre
  parênteses — o Python junta tudo de volta no mesmo valor.

```python
# antes
    text = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa bbbbbbbbbbbbbbbb"  # o texto

# depois do fix
    # o texto
    text = (
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa "
        "bbbbbbbbbbbbbbbb"
    )
```

```text
shortened 1 long line(s) ruff format cannot break (comments wrapped, strings split into concatenated parts, docstrings wrapped by word):
  mod.py:2 [comment+string]
```

!!! check "Só entra o que é provado igual"
    Antes de gravar, o `fix` compara a AST do arquivo antes e depois.
    Comentário não entra na AST e o parser junta string concatenada numa
    constante só, então uma reescrita certa sempre passa. Qualquer outra
    coisa — um `\N{...}` cortado no meio, comentário empurrado para
    dentro de uma continuação com `\` — muda a AST, e a linha fica como
    estava.

Fica de fora, de propósito: comentário de ferramenta (`noqa`,
`type: ignore`, `fmt:`, `pragma`…), que precisa ficar na linha que
governa; f-string e string com três aspas que não é docstring; e
palavra mais longa que uma linha (URL, por exemplo).

#### Docstring longa

O `ruff format` não quebra texto de docstring, e docstring não pode virar
pedaços concatenados (o Python só aceita **um** literal como docstring).
Mas o texto dela pode ser quebrado num espaço, e o `fix` faz isso — por
palavra, com a indentação do estilo Google:

- a primeira linha de uma entrada de `Args:`, `Attributes:`, `Raises:`,
  `Returns:` ou `Yields:` continua **um nível (4 espaços) mais fundo**, e
  a cabeça `nome (tipo):` nunca é partida;
- linha de parágrafo continua na mesma indentação; item de lista
  continua embaixo do texto do item;
- `` `código inline` `` não é partido no meio.

```python
# antes (line-length = 79)
    def __init__(self, repository: object):
        """
        Inicializa o serviço com o repositório de favoritos de rotas de motorista.

        Args:
            repository (DriverRouteFavoriteRepository): O repositório de favoritos de rotas de motorista
        """

# depois do fix
    def __init__(self, repository: object) -> None:
        """
        Inicializa o serviço com o repositório de favoritos de rotas de
        motorista.

        Args:
            repository (DriverRouteFavoriteRepository): O repositório de
                favoritos de rotas de motorista
        """
```

```text
added `-> None` to 1 `__init__` method(s) (ANN204, safe for `__init__` alone):
  service.py:2
shortened 2 long line(s) ruff format cannot break (comments wrapped, strings split into concatenated parts, docstrings wrapped by word):
  service.py:4 [docstring]
  service.py:7 [docstring]
```

Só a **docstring** — a primeira expressão de módulo, classe ou função,
achada pela AST — é quebrada. Outra string com três aspas (SQL,
template) é dado do programa e fica como está. A prova é a mesma: a AST
de tudo que não é docstring tem de sair idêntica, e cada docstring tem
de manter as mesmas palavras na mesma ordem. Rodar o `fix` de novo não
muda nada.

Fica de fora, e o motivo sai no relatório:

- **código**: doctest (`>>>`, `...`), bloco cercado (```` ``` ````),
  bloco literal depois de `::`, seção `Example:`/`Examples:` e bloco
  indentado embaixo de um parágrafo ou de um cabeçalho que não é de
  prosa (`Uso:`), que pode ser exemplo;
- **marcação**: linha de tabela (`|`), linha de régua (`---`), título
  Markdown, diretiva reST;
- **palavra mais longa que a linha** (URL, nome comprido);
- **o resumo** (`"""Resumo...`), quando o projeto liga D205, D400 ou D415
  — essas regras querem o resumo numa linha só. Sem nenhuma delas, o
  resumo também é quebrado por palavra; docstring de uma linha só ganha
  as aspas de fechamento na linha de baixo.

!!! note "`__init__` sem `-> None` também sai consertado"
    O ruff marca como unsafe todo fix do ANN204, então sem `--unsafe` o
    `def __init__(self, x: int):` ficava para trás. Para `__init__` o fix
    não erra: o Python levanta `TypeError` se o `__init__` devolver
    qualquer coisa além de `None`. O `fix` aplica **só** esse — o
    `-> None` do `__init__`, a edição que o próprio ruff propõe — e
    deixa os outros ANN204 (`__str__`, `__len__`…) e todo o resto de
    unsafe para o `--unsafe`. Só acontece quando o projeto liga o ANN204.

#### O que sobra

Nome pontuado, nome longo e expressão não têm reescrita mecânica — e
quebrá-los à mão é desfeito pelo próximo `ruff format`. Para esses, o
`fix` explica cada linha logo abaixo do relatório do ruff:

```text
1 line(s) still too long after ruff format — the line-length setting was applied; the formatter has nowhere to break these:
  controller.py:5 [dotted-name] `notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING`
    ruff format never splits a dotted name, and drops parentheses that do not make the line fit. Shorten the expression: import or alias the attribute, move the choice into a table or constant, or lower the indentation.
1 residual violation(s): 1 with no autofix (edit by hand).
```

O rótulo entre colchetes diz o que está no ponto onde a linha estoura:

| Rótulo | O que é | O que resolve |
| --- | --- | --- |
| `dotted-name` | nome pontuado (`modulo.CONSTANTE`) | alias, tabela/constante, indentação menor |
| `name` | um nome sozinho longo demais | renomear ou indentar menos |
| `string` | string que o `fix` não pôde partir (f-string, três aspas, palavra longa) | partir à mão em pedaços concatenados |
| `docstring` | linha de docstring que o `fix` não quebrou; o motivo vem junto (código, marcação, palavra longa, resumo) | encurtar o código ou a palavra, ou reescrever a linha |
| `comment` | comentário que o `fix` não pôde quebrar (pragma, palavra longa) | quebrar à mão ou levar para a docstring |
| `expression` | qualquer outra coisa | extrair variável ou indentar menos |

A última linha separa o que **não tem autofix** do que o `fix --unsafe`
resolveria — sem ela, `Found 5 errors` não diz se vale rodar de novo.

!!! tip "Leve a escolha para uma tabela"
    No exemplo acima, a indentação vem do `match`. Trocar o `match` por
    um dicionário no nível do módulo tira quatro níveis e a linha cabe
    exatamente em 79, sem alias:

    ```python
    import notifications

    TEMPLATES: dict[str, str] = {
        "waiting": notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING,
    }


    class AloController:
        def template(self, kind: str) -> str:
            return TEMPLATES.get(kind, "")
    ```

!!! note "E o `# noqa: E501`?"
    Funciona, mas esconde o problema até o próximo refactor tirar o
    `noqa` — que foi exatamente como esse caso apareceu. Prefira mudar a
    forma do código.

## Um comando por vez

```bash
tempest-cli lint src/
tempest-cli fmt-check
tempest-cli type meupacote
tempest-cli test tests/unit
```

`test` repassa o caminho ao pytest como filtro; sem argumento, roda a
suíte inteira.

## A suíte em paralelo (o padrão)

Suíte cujos testes já são isolados (banco por teste, nada de estado
global) paga o tempo serial sem comprar nada. Por isso `test` e `check`
espalham a suíte pelos núcleos com o
[pytest-xdist](https://pytest-xdist.readthedocs.io/) **sem você pedir**:

```bash
tempest-cli test                     # -n auto: um worker por núcleo
tempest-cli test -w 4                # quatro workers
tempest-cli test tests/unit          # o alvo continua sendo repassado
tempest-cli check                    # o gate completo, com o passo de teste em paralelo
tempest-cli test --serial            # um processo só (para --lf / --ff, ou depurar)
```

Por baixo, vira `pytest -n <workers> -p no:cacheprovider [alvo]`. O
`-p no:cacheprovider` existe porque vários workers escrevendo
`.pytest_cache` ao mesmo tempo é corrida à toa — e é esse cache que o
`--lf` / `--ff` leem, então esses dois são coisa de `--serial`.

Numa suíte de serviço FastAPI com 1136 testes (banco SQLite in-memory por
teste), numa máquina de 12 CPUs: **262 s** em série, **37,6 s** com
`-n auto` — o mesmo resultado, 1136 passed.

`--workers` (`-w`) aceita o que o `pytest -n` aceita: um inteiro, `auto`
(o padrão) ou `logical`. Com `--serial` ele é erro de uso (saída 2), em
vez de ser ignorado em silêncio.

!!! info "`auto` conta núcleo físico quando o `psutil` está instalado"
    É o pytest-xdist que decide: com `psutil` importável, `auto` é o número
    de núcleos **físicos**; sem ele, o de CPUs lógicas. Numa máquina de 6
    núcleos e 12 threads, com `psutil` no ambiente, `auto` subiu
    `created: 6/6 workers`. Quer as 12 threads? `-w logical` ou `-w 12`.

!!! note "Por que flag, e não `tempest-cli test serial`"
    `test` já recebe um caminho posicional. `test fast` continua
    significando "rode o pytest na pasta `fast/`" — um subcomando com esse
    nome quebraria quem tem essa pasta.

### Sem o pytest-xdist

Antes de rodar qualquer coisa, a CLI pergunta ao **mesmo interpretador
que vai rodar o pytest** se ele importa o `xdist` — não ao interpretador
da própria CLI, que sob `uv tool install` ou pipx mora em outro ambiente.
Faltou, depende de quem pediu o paralelismo:

- **Ninguém pediu (o padrão):** a suíte roda em série, com um aviso no
  stderr dizendo o que instalar. `tempest-cli test` continua funcionando
  em projeto que nunca instalou o pytest-xdist — só fica mais lento.

    ```console
    $ tempest-cli test
    note: pytest-xdist is not installed in the environment pytest runs in (.venv/bin/pytest), so the suite runs serially. Install it with 'uv add --dev pytest-xdist' — or a bundle that carries it, 'uv add --dev "tempest-cli[tools]"' or 'uv add --dev "tempest-fastapi-sdk[tests]"' — to run it in parallel.
    ```

- **`--fast` explícito:** o paralelismo vira exigência. A mensagem diz o
  que instalar e a saída é **127**, sem rodar nada:

    ```console
    $ tempest-cli test --fast
    error: --fast needs pytest-xdist, which is not installed in the environment pytest runs in (.venv/bin/pytest). Install it with 'uv add --dev pytest-xdist' — or a bundle that carries it, 'uv add --dev "tempest-cli[tools]"' or 'uv add --dev "tempest-fastapi-sdk[tests]"' — and retry, or pass --serial to run the suite serially.
    $ echo $?
    127
    ```

No `check` essa checagem acontece **antes** do primeiro passo: com
`--fast`, não adianta esperar lint e mypy terminarem para descobrir que o
teste não vai rodar.

### Teste que só falha em paralelo

O paralelismo expõe teste que depende de ordem ou de máquina ociosa:
dois testes escrevendo o mesmo arquivo, a mesma porta, um global de
módulo, um `sleep` fixo esperando algo que, com os núcleos ocupados,
demora mais. Antes de tratar a falha como regressão, rode o teste
**sozinho e em série**:

```bash
tempest-cli test --serial "tests/test_scheduler.py::test_lease_expires"
```

- **Passou sozinho**: o defeito é o isolamento do teste, não a mudança
  em revisão. Conserte o teste (arquivo em `tmp_path`, porta livre,
  espera por condição em vez de `sleep`).
- **Falhou sozinho também**: é regressão de verdade.

## O que cada um devolve

O código de saída é o da ferramenta, sem tradução:

```bash
tempest-cli lint; echo "saiu $?"
```

Só há um código próprio: **127**, quando a ferramenta não está em nenhum
dos lugares onde a CLI procura — ambiente da execução, `PATH`, `uv run
--with` — e aí a mensagem diz qual faltou e como instalá-la. A ordem de
busca está em [Instalação](installation.md#de-onde-vem-o-ruff-o-mypy-e-o-pytest).
O mesmo 127 sai do `--fast` explícito quando o pytest-xdist não está no
ambiente do pytest; sem a flag, a falta dele só deixa a suíte em série.

## Recap

- `check` é lint + fmt-check + type + test, nessa ordem, parando na
  primeira falha.
- `fix` é a passada que conserta; `--unsafe` só quando você for revisar.
- Comentário e string longos o `fix` encurta sozinho, com a AST provada
  igual. O E501 que sobra é linha sem reescrita mecânica: o `fix` diz o
  token e a ação — mude a forma do código.
- `test` e `check` rodam a suíte em paralelo por padrão, com pytest-xdist
  (`-n auto`, `-w N` para escolher); `--serial` desliga. Sem o
  pytest-xdist, o padrão cai para série com um aviso, e o `--fast`
  explícito vira erro 127. Teste que só falha em paralelo se confere
  rodando-o sozinho, com `--serial`.
- Código de saída é o da ferramenta; 127 significa ferramenta (ou o
  pytest-xdist que o `--fast` exige) ausente.
