# 저장소 관리 안내 (관리자용)

저장소 운영자용 문서입니다. 사용법은 [README.md](README.md)를 참고하세요.

## 법령 자동 갱신

| 단계 | 누가 | 하는 일 |
|---|---|---|
| 1. 감지 | 자동 (매주 월요일 09:00, 관리자 컴퓨터) | 법령·고시마다 새로 시행된 판이 있는지 확인 |
| 2. 원문 수집 | 자동 | 새 판의 원문을 `reference/law/`에 저장 |
| 3. 대조 | 자동 | 테스트를 돌려 규칙이 인용한 조문이 바뀌었는지 확인 |
| 4. PR 올리기 | 자동 | 받은 원문, 테스트 결과, 확인할 조문 목록을 `law-update` 브랜치 PR로 올림 |
| 5. 규칙 값 수정 | **사람** | 바뀐 조문과 부칙을 읽고 규칙 값을 고치거나 "값은 그대로"라고 기록 |
| 6. 병합 | **사람** | 테스트가 통과하면 병합 |

자동 작업은 규칙 값(`reference/rules/*.json`)을 수정하지 않으므로, 세율·한도는 사람이 확인해야만 바뀝니다.
새 법령이 없는 주에는 PR이 생기지 않고, 이전 PR이 열려 있으면 그 PR을 갱신합니다.

### GitHub Actions를 쓰지 않는 이유

국가법령정보 OpenAPI는 인증키 신청 때 등록한 IP·도메인의 요청만 받습니다. GitHub 서버는 실행할 때마다 IP가 바뀌어 등록할 수 없고,
호출하면 "사용자 정보 검증에 실패하였습니다" 오류가 납니다. 따라서 IP를 등록한 컴퓨터의 작업 스케줄러로 실행합니다.

## 초기 설정 (Windows)

1. [국가법령정보 공동활용](https://open.law.go.kr)에서 OpenAPI 인증키를 받고, 마이페이지에 **이 컴퓨터의 공인 IP**를 등록합니다(무료).
2. 저장소 폴더에 `.env` 파일을 만들고 `LAW_OC=인증키`를 적습니다. `.env`는 Git에 올라가지 않습니다.
3. [GitHub CLI](https://cli.github.com)(`gh`)를 설치하고 `gh auth login`으로 로그인합니다 (PR·이슈를 올릴 때 씁니다).
4. 시험 실행합니다: `python tools/law_update_local.py --dry-run` (점검만 하고 GitHub에는 올리지 않음)
   마지막 줄이 `새로 받은 법령이 없습니다` 또는 `새 법령을 받았습니다`면 정상입니다. "조회 실패"가 나오면 인증키와 등록 IP를 확인하세요.
5. 작업 스케줄러에 등록합니다: `powershell -ExecutionPolicy Bypass -File tools\law_update_local_register.ps1`
   (작업 이름 `tax-agent-law-update`, 매주 월요일 09:00. 그 시간에 꺼져 있었으면 다음 부팅 때 실행되며, 콘솔 창 없이 로그인한 사용자 권한으로 실행됩니다.)

해제: `Unregister-ScheduledTask -TaskName "tax-agent-law-update" -Confirm:$false`

## 참고 사항

- 작업은 별도 사본(`%LOCALAPPDATA%\tax-agent-lawjob\repo`)에서 진행되고 매번 `origin/main`에 맞추므로, 작업 중인 폴더에는 영향이 없습니다.
  기록은 `%LOCALAPPDATA%\tax-agent-lawjob\last.log`에 남습니다.
- 조회가 한 건이라도 실패하면(인증키 오류, 공인 IP 변경 등) 저장소에 "법령 갱신 점검 실패 (PC 자동 실행)" 이슈가 열립니다.
  공인 IP가 바뀐 경우 open.law.go.kr에 새 IP를 등록하고 이슈를 닫습니다.
- 자동으로 올라온 PR에도 `테스트` 워크플로가 실행됩니다(사용자 계정으로 올리기 때문). 결과는 PR 본문에도 있습니다.
- 국세청 자료(기본통칙·집행기준·책자·경비율 고시·업종코드 연계표)는 자동 갱신 대상이 아닙니다. 새 판이 나오면
  `reference/nts/README.md`, `reference/expense-rates/README.md`, `reference/ksic/README.md`에 적힌 방법으로 받고 [NOTICE.md](NOTICE.md)의 기준일을 수정합니다.

## PR 처리

1. PR 본문의 "점검 결과"에서 `✗`로 표시된 조문을 확인합니다.
2. `python tools/audit_rules.py <연도> --diff`로 변경 내용을 확인합니다.
3. 같은 법령의 `_부칙.md`에서 적용 시기를 확인합니다. 시행일과 적용 시기는 다를 수 있습니다.
4. 규칙 값을 수정합니다. 값이 그대로면 규칙 파일의 `개정점검`에 판단을 적습니다.
5. `python -m unittest discover tests`가 통과하면 병합합니다.

Claude Code에서 PR 브랜치를 받아 "이 법령 갱신 PR 처리해줘"라고 하면 `CLAUDE.md` 6장의 순서대로 진행됩니다. 최종 확인과 병합은 직접 해야 합니다.

## 수동 갱신

```
python tools/update.py            # 확인만
python tools/update.py --fetch    # 새 판 받기
python -m unittest discover tests
```

`.env`에 `LAW_OC=인증키`가 있어야 합니다.

## 새 귀속연도

연초에 `python tools/new_year_rules.py <연도>`로 잠정 규칙을 만듭니다. 과세기간이 끝나고 12월 31일 시행판과 경비율 고시를 받으면
`상태`를 `확정`으로 바꿉니다. 자세한 내용은 `CLAUDE.md` 6장과 `tools/new_year_rules.py` 설명을 참고하세요.
