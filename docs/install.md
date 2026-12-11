# 설치

[README](../README.md) "시작하기"의 상세 설명입니다.

## 1. 준비물

- **Claude**: [데스크톱 앱](https://claude.com/download) 또는 터미널용 [Claude Code](https://docs.claude.com/claude-code). 유료 요금제나 API 키가 필요합니다.
- **Python 3.10 이상**: 없으면 첫 질문 때 동의를 받아 Windows 설치 도구(winget)로 python.org 공식 배포판을 설치합니다. 회사 PC처럼 설치가 막힌 환경에서는 [python.org](https://www.python.org/downloads/)에서 직접 받아 설치하고, 설치할 때 "Add python.exe to PATH"를 체크합니다. 추가 패키지는 필요 없습니다(3.14에서 확인).
- 국가법령정보 인증키는 필요 없습니다. 새 법령을 직접 받거나 판례를 검색할 때만 씁니다([정확성 문서](accuracy.md#법이-바뀌면)).

## 2. 폴더 받기

- **ZIP**: 저장소 페이지 위쪽 **Code** → **Download ZIP**으로 받아 압축을 풉니다. Windows에서 풀면 `KR_tax_agent-main\KR_tax_agent-main`처럼 폴더가 두 겹이 됩니다. `README.md`와 `tools` 폴더가 바로 보이는 안쪽 폴더가 작업 폴더입니다.
- **Git**:

  ```
  git clone --depth 1 https://github.com/kmk01-kr/KR_tax_agent.git
  ```

법령 원문이 들어 있어 용량은 약 140MB입니다.

## 3. 열기

**데스크톱 앱**

1. Claude 앱의 **Code** 탭을 엽니다.
2. 작업 폴더로 받은 폴더를 고릅니다.
3. `처음인데 어떻게 쓰는지 알려줘`라고 입력합니다.

**터미널**

Windows PowerShell 기준입니다. [Node.js](https://nodejs.org)가 필요합니다.

```powershell
npm.cmd install -g @anthropic-ai/claude-code   # 설치 (처음 한 번)
claude.cmd auth login                          # 로그인 (처음 한 번)
cd 받은_폴더
claude.cmd
```

실행 후 `처음인데 어떻게 쓰는지 알려줘`라고 입력합니다. PowerShell은 스크립트 실행 제한 때문에 `npm`, `claude`가 막히는 경우가 있어 `.cmd`를 붙였습니다. macOS·Linux에서는 `.cmd` 없이 입력합니다.

## 4. 설치 점검 (선택)

```
python tools/doctor.py
```

Python 버전, 계산 가능한 귀속연도, 법령을 받은 날, 표본 계산 결과가 표로 나옵니다. "쓸 수 있는 상태입니다"가 보이면 정상입니다. `처음인데 어떻게 쓰는지 알려줘`라고 입력해도 같은 점검이 실행됩니다.

계산 규칙을 법령 원문과 다시 대조하려면 전체 테스트를 실행합니다(1~2분, 마지막 줄 `OK`).

```
python -m unittest discover tests
```

## 자주 나는 문제

<details>
<summary><b>세무 사무소 창이 뜨지 않습니다</b></summary>

ZIP을 풀 때 생긴 바깥 폴더에서 Claude를 연 경우입니다. 설정이 적용되지 않아 창이 뜨지 않고, 계산할 때마다 허용 여부를 묻습니다. Claude를 끝내고 `README.md`와 `tools` 폴더가 바로 보이는 안쪽 폴더에서 다시 엽니다. `python tools/doctor.py`를 실행하면 "연 폴더" 항목으로 알려 줍니다.
</details>

<details>
<summary><b>python 명령이 없다고 나옵니다</b></summary>

Windows에서는 `python` 대신 `py`만 되는 경우가 있으니 `py`로 바꿔 실행합니다. `python`을 실행했는데 `Python` 한 단어만 나오고 끝나는 경우도 같습니다(Windows에 기본으로 들어 있는 Microsoft Store 바로가기가 실행된 것).
둘 다 안 되면 Python을 다시 설치하면서 "Add python.exe to PATH"를 체크하세요.
</details>

<details>
<summary><b>한글이 깨져 보입니다</b></summary>

Windows PowerShell에서 도구를 직접 실행할 때 생깁니다. 같은 창에서 아래 명령을 한 번 실행하고 다시 시도합니다.

```
$env:PYTHONIOENCODING = "utf-8"
```

Claude를 통해 쓸 때는 Claude가 결과를 정리해 보여 주므로 대개 문제되지 않습니다.
</details>

<details>
<summary><b>명령을 실행해도 되냐는 창이 뜹니다</b></summary>

계산·조회 도구는 `.claude/settings.json`에 미리 허용되어 있어 묻지 않습니다. 법령을 새로 받거나 저장소를 고치는 도구는 실행 전에 확인을 요청하니, 내용을 보고 허용 여부를 정하면 됩니다.
</details>

<details>
<summary><b>테스트가 실패합니다</b></summary>

대부분 압축이 덜 풀렸거나 파일이 빠진 경우입니다. 폴더를 다시 받아도 실패하면 실패한 줄을 붙여 Issues에 알려 주세요.
</details>

<details>
<summary><b>"그 연도의 계산 규칙 파일이 없습니다"라고 나옵니다</b></summary>

규칙 파일이 있는 귀속연도만 계산합니다. 지원 연도는 `reference/rules/` 폴더의 파일 이름으로 확인할 수 있습니다.
</details>
