# TokenScope 1.2 빠른 시작

AI가 코드를 읽기 전에 필요한 토큰 수를 로컬에서 추정합니다. MCP 서버는 파일 본문을 반환하지 않습니다. 에이전트가 어떤 파일을 실제로 읽을지는 사용하는 도구와 지시에 따라 달라집니다.

## Windows에서 설치하기

Python 3.11 이상과 Git을 준비하고 PowerShell에서 실행하세요.

```powershell
git clone https://github.com/stickleetoto/TokenScope.git
cd TokenScope
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[mcp]"
.\.venv\Scripts\python.exe -m tokenscope --version
.\.venv\Scripts\python.exe -m tokenscope scan src\tokenscope\scanner.py --budget 2000
```

첫 실행 때 토크나이저가 어휘 파일을 내려받을 수 있습니다. GUI를 열려면 마지막 명령에서 `-m tokenscope`까지만 실행하세요.

## 500토큰으로 몇 행까지 읽을 수 있을까?

```powershell
.\.venv\Scripts\python.exe -m tokenscope fit src\tokenscope\scanner.py --budget 500
.\.venv\Scripts\python.exe -m tokenscope fit src\tokenscope\scanner.py --budget 500 --start 62 --json
```

기본 인코딩과 LF 줄바꿈에서 첫 명령은 1~61행을 495토큰으로 계산합니다. 두 번째 명령은 62행부터 이어서 계산합니다. 파일이 바뀌거나 줄바꿈이 다르면 결과가 달라질 수 있으니 실제 출력의 `next_line` 값을 사용하세요.

MCP에서는 한 파일을 지정하고 `fit`을 켜세요. 여러 파일의 순서를 정하는 `plan`과는 따로 사용합니다.

```json
{
  "paths": ["src/tokenscope/scanner.py"],
  "budget": 500,
  "fit": true,
  "compact": true
}
```

- `decision`은 요청한 범위 전체에 대한 판정입니다. `over_budget`이어도 `fit.lines`에 예산 안에서 읽을 수 있는 구간이 있을 수 있습니다.
- `fit.status`가 `partial`이면 추천한 범위만 읽고, 더 필요할 때 `next_line`부터 다시 요청하세요. `ranges`로 시작과 끝을 지정할 수 있습니다.
- `no_fit`이면 첫 행 하나가 예산보다 큽니다. `first_line_tokens`로 필요한 양을 확인하세요. 빈 파일은 `empty`, 검사하지 못한 파일은 `fit: null`로 구분합니다.
- 토큰 수가 항상 행 수에 비례하지는 않습니다. 추천 구간을 통째로 계산해 예산을 확인하며, 더 긴 구간이 들어갈 수도 있습니다.
- 예시의 파일 본문은 495토큰이고 도구 요청과 응답에 140토큰이 따로 들었습니다. 전체 대화 예산을 잡을 때는 도구 설명과 대화 기록도 고려하세요.

## MCP 연결하기

[설정 예시](README.md#claude-desktop-configuration-example)의 `command`에는 위 가상 환경의 Python 절대 경로를, `--root` 뒤에는 검사할 프로젝트 경로를 넣으세요. 아래 예시는 TokenScope 저장소 자체를 루트로 지정한 경우입니다.

`check_before_read`에 다음 인자를 전달합니다.

```json
{
  "paths": ["src/tokenscope/scanner.py", "src/tokenscope/cache.py"],
  "ranges": {"src/tokenscope/scanner.py": [1, 40]},
  "budget": 300,
  "compact": true,
  "plan": true
}
```

기본 인코딩인 `o200k_base`로 v1.2 소스를 검사하면 첫 파일의 1~40행은 275토큰, 두 번째 파일 전체는 798토큰입니다. 합계가 1,073토큰이라 예산을 넘지만 첫 구간은 읽을 수 있습니다.

| 응답 | 해석 |
| --- | --- |
| `complete: true` | 요청한 항목을 모두 계산했습니다. |
| `plan.read: [0]` | 첫 파일에서 요청한 1~40행만 읽습니다. |
| `plan.defer: [1]` | 두 번째 파일은 뒤로 미룹니다. |
| `plan.remaining: 25` | 추천한 구간을 읽고 남는 파일 본문 예산입니다. |

행 번호는 1부터 시작하며 끝 행도 포함합니다. 파일 번호는 0부터 시작합니다. 여러 루트를 등록했다면 절대 경로를 사용하세요. `root_index`는 `list_allowed_roots`가 반환한 목록에서 각 파일이 속한 루트의 번호입니다.

## 결과를 사용할 때

- `complete`가 거짓이면 건너뛴 파일의 사유부터 확인하세요. 총합은 계산한 항목만 포함하며 추천 계획은 제공하지 않습니다.
- 계획은 입력 순서를 우선합니다. 중요한 파일부터 나열하고 실제로 읽을 때도 같은 범위를 지정하세요.
- 파일 예산에는 대화 기록과 도구 호출 비용이 빠져 있습니다. 작은 파일 하나를 한 번만 검사하면 도구를 불러오는 비용이 더 클 수 있습니다. [비교 실험](benchmarks/README.md)에서 조건별 수치를 확인할 수 있습니다.
