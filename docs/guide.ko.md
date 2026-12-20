# [API in Codex](../README.ko.md) 사용 안내

공식 Codex 데스크톱 앱에 **Project API** 전용 창을 엽니다. 이 창의 모델 요청은 현재 PC에 저장한 OpenAI 프로젝트 키를 사용합니다. 평소 쓰던 Codex의 로그인, 공급자, 모델 목록은 그대로 유지됩니다.

**0.16.2** · [English](guide.md) · [ZIP 다운로드](https://github.com/ae-seol/api-in-codex/archive/refs/heads/main.zip) · [원격 단독 실행을 제외한 이유](remote-findings.ko.md)

## 처음 사용하기

1. [공식 데스크톱 앱](https://openai.com/codex/)을 설치합니다. 앱에 포함된 Codex CLI를 사용할 수 있습니다. 앱에 플러그인을 지원하는 CLI가 없다면 [최신 CLI](https://github.com/openai/codex)를 설치합니다. ZIP을 풀고 아래 설명대로 진행합니다.
2. **로컬 프로젝트** 채팅에서 **@API in Codex**를 선택하면 기본 브라우저에 설정창이 열립니다. 예전 명령이 보이면 새 로컬 채팅에서 다시 선택합니다.
3. **Project**에 현재 폴더가 표시됩니다. **Change**에서 저장된 프로젝트를 고르거나 절대 경로, 로컬 채팅 링크 `codex://threads/<id>`를 입력할 수 있습니다. Windows에서는 이 PC의 WSL 폴더도 선택할 수 있습니다.
4. 프로젝트 키는 설정창의 **Project key**에만 넣습니다. 처음에는 **New chat → Save and run**, 다음부터는 **Run**을 누릅니다. 열린 API 창에서 평소처럼 입력합니다. 다시 Run을 누르면 기존 API 프로필을 재사용해 새 채팅을 엽니다.
5. 이전 대화를 이어가려면 **Continue**에서 채팅을 고릅니다. 왼쪽의 Codex 또는 API 표시는 대화가 저장된 프로필입니다.

<img src="settings.png" width="440" alt="프로젝트와 키를 확인하고 새 채팅을 여는 설정창">

플러그인을 호출한 기존 채팅은 기존 공급자를 계속 사용합니다. 훅, 대화 자동 전달, Send 자동화, 기기 간 키 복사는 없습니다. 두 창이 같은 프로젝트 파일을 사용하므로 같은 파일을 동시에 수정하면 충돌할 수 있습니다.

## 설치와 업데이트

| 환경 | 압축을 푼 폴더에서 할 일 |
| --- | --- |
| Windows | `Install.cmd`를 실행합니다. 설정창을 나중에 열려면 `.\Install.cmd --no-open`, 설치 확인은 `--verify`, 선택 사항인 시작 메뉴 바로가기는 `--shortcut`입니다. |
| macOS | Python 3.11 이상과 서명된 공식 앱을 준비합니다. 앱을 응용 프로그램 폴더에 두고 `python3 -I -B -X utf8 install.py install`을 실행합니다. 설치 확인은 마지막 인자를 `verify`로 바꿉니다. |
| Linux | `python3 -I -B -X utf8 install.py install-quiet`로 CLI 설치·검증·상태 확인·진단을 할 수 있습니다. 데스크톱 창은 Windows와 macOS에서 지원합니다. WSL 폴더는 Windows 앱에서 선택합니다. |

플러그인에 자체 제작한 EXE는 없습니다. Windows는 Codex 런타임을 포함해 설치된 Python 3.11 이상을 먼저 찾습니다. 없으면 설치 프로그램이 python.org에서 전용 x64 런타임을 내려받아 SHA-256을 확인합니다. PowerShell 정책으로 실행이 막히면 정책을 바꾸지 않고 Python 3.11 이상으로 `python -I -B -X utf8 .\install.py install`을 실행할 수 있습니다.

업데이트는 **@API in Codex update**를 사용하거나 최신 ZIP에서 설치 프로그램을 다시 실행합니다. 업데이트 후 작업을 마치면 **API 프로필 창만 한 번 완전히 종료**하고 다시 Run을 누르세요. 앱은 시작할 때 모델 목록을 불러옵니다.

API 프로필의 프로젝트 목록이 비어 있으면 첫 실행 시 선택한 폴더 하나를 등록하고 요청한 채팅을 엽니다. 이미 등록한 프로젝트와 일반 Codex의 설정, 로그인, 폴더 신뢰 설정은 그대로 둡니다. 공식 앱이 신뢰 확인을 요청하면 직접 검토하세요. 앱의 저장 형식이 바뀌어 기존 프로젝트 목록을 확인할 수 없으면 공식 앱에서 처음 설정하는 화면이 나타날 수 있습니다.

## 이어쓰기와 복귀

| 버튼 | 작동 방식 |
| --- | --- |
| **Open original** | 선택한 대화를 해당 프로필에서 그대로 엽니다. |
| **Fork to API** | 선택한 대화 기록을 복사해 새 API 채팅을 엽니다. 이어서 질문하면 이전 메시지와 도구 결과도 프로젝트 API에 전달될 수 있습니다. |
| **Fork to Codex** | 선택한 API 대화를 일반 Codex의 새 채팅으로 복사합니다. 원본은 보존됩니다. |
| **Return as a new Codex chat** | New chat과 Fork to API에서 기본으로 켜집니다. 새 대화 내용이 생긴 뒤 API 앱을 종료하면 일반 Codex에 새 분기가 만들어집니다. 빈 채팅과 변경 없는 대화는 건너뜁니다. |

<img src="chats.png" width="400" alt="일반 대화에서 API로 분기"> <img src="api.png" width="400" alt="API 대화에서 일반 Codex로 복귀">

탭만 닫으면 자동 복귀가 시작되지 않습니다. **Windows**에서는 API 앱 프로세스가 종료되거나 화면에 보이던 API 창이 모두 사라진 뒤 약 10초가 지나면 복귀를 시도합니다. **macOS**에서는 API 앱에서 **⌘Q**를 눌러 완전히 종료하세요. 빨간 닫기 버튼만 누르면 앱이 계속 실행될 수 있습니다. 복귀를 켜고 연 채팅만 대상입니다. 수동 복귀는 **Continue → API 대화 선택 → Fork to Codex**를 사용합니다. 두 프로필의 채팅 ID는 서로 다르며 원본에 내용을 자동으로 합치지 않습니다.

대화를 분기하기 전에 진행 중인 답변을 마쳐 주세요. 복귀한 대화는 일반 Codex의 프로젝트 목록에서 직접 엽니다. 자동으로 화면을 전환하지 않습니다. 앱에 내장된 CLI를 우선 사용해 새 메시지를 쓰기 전에도 복사본이 목록에 보이도록 합니다. 앱 버전에 따라 목록에 늦게 나타나면 설정창에서 **Continue → Codex 대화 → Open original**을 사용하세요. **Refresh**, **Rescan**, **Include unassigned chats**로 두 프로필을 다시 조회할 수도 있습니다. [프로젝트 선택 화면](projects.png)

## 모델·과금·개인정보

- 새 프로필은 **GPT-6.3 Astra · Standard**로 시작하고 추론 강도는 모델 기본값을 따릅니다. 기존에 선택한 강도는 유지됩니다. API 창의 모델 목록에서 속도와 추론 강도를 바꿀 수 있습니다. **Fast**는 추가 요금이 들 수 있습니다.
- 설정창에는 API가 제공한 마지막 응답의 입력·출력 토큰 수가 표시됩니다. **@API in Codex status**는 프로필 전체에서 가장 최근의 응답 한 건을 보여 줍니다. 캐시된 입력과 추론 토큰은 각각 입력과 출력에 이미 포함됩니다. 요청 속도는 `requestedTier`, 실제 속도는 `serviceTier`로 표시합니다.
- 플러그인은 Codex가 보낸 요청에 프롬프트를 덧붙이지 않습니다. Codex는 지침, 도구 정의, 대화 기록을 포함할 수 있습니다. 도구를 쓰거나 문맥을 압축할 때는 질문 하나에도 여러 요청이 생길 수 있습니다. 총사용량은 [API 대시보드](https://platform.openai.com/usage)에서 확인하세요.
- 파일 작업, 도구 실행, 샌드박스, 승인은 공식 앱이 관리합니다. 이미지 첨부, 도구 결과, 문맥 압축을 포함한 모델 요청은 OpenAI 프로젝트 API로 가며 요금이 발생할 수 있습니다. 계정 전용 기능은 이용 범위가 달라질 수 있습니다. 실제 청구는 API 대시보드에서 확인하세요.
- 설정창은 `127.0.0.1`의 임의 포트와 일회용 링크를 사용합니다. 15분 동안 사용하지 않으면 만료됩니다. 전용 프로필과 대화는 `~/.api-in-codex/official`에 따로 저장합니다. API 어댑터는 인증된 로컬 요청만 받습니다. 플러그인은 프로젝트 키를 명령줄 인자, 채팅, 로그에 남기지 않습니다.
- 이 PC의 같은 OS 사용자가 실행하는 로컬 플러그인 프로필들은 저장 키 하나를 공유합니다. Windows는 DPAPI를 사용합니다. macOS는 새로 저장하는 키를 Keychain과 해시 검증된 [libsodium](https://www.nuget.org/packages/libsodium/1.0.22)으로 보호합니다. 첫 저장 시 라이브러리를 내려받으며 이전 형식도 읽을 수 있습니다. **Edit → Forget**은 이 기기의 저장 키만 지웁니다. 예전에 다른 기기에 복사한 키는 유지됩니다.
- 등록 해제는 `.\Install.cmd --remove` 또는 `python3 -I -B -X utf8 install.py remove`로 합니다. 설정과 대화는 남습니다. 저장 키까지 지우려면 등록 해제 전에 Forget을 사용하세요.

이 버전은 로컬 전용입니다. 기존 Codex Remote에서 메시지를 전달하면 원격 기본 모델 턴이 소모됐습니다. [실패 기록](remote-findings.ko.md)에 Send 우회와 실행 환경, 공식 패널 시험 결과를 정리했습니다.
