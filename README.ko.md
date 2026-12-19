# API in Codex · 0.15.0

공식 앱의 API 전용 프로필에서 대화합니다. Windows에서는 기존 Codex Remote 연결로 다른 컴퓨터의 프로젝트 도구도 쓸 수 있습니다. 기본 로그인과 모델 설정은 유지됩니다.

[English](README.md) · [설치 ZIP](https://github.com/ae-seol/api-in-codex/archive/refs/heads/main.zip)

## 로컬에서 시작하기

1. Windows에서는 ZIP을 풀고 `Install.cmd`를 실행합니다. Codex 데스크톱 앱과 CLI가 필요합니다. 설치된 버전을 확인하려면 `.\Install.cmd --verify`를 사용합니다.
2. 이 컴퓨터의 **로컬 채팅**에서 `@API in Codex`를 선택해 보냅니다. **Change**에서 로컬 폴더, WSL 또는 이미 연결된 원격 프로젝트를 선택할 수 있습니다.
3. 처음에는 설정창의 **Project key**에만 키를 입력하고 **Save and run**을 누릅니다. 이후에는 **Run**만 누르면 됩니다. 키 교체와 삭제는 **Edit**에 있습니다.
4. **Project API** 창의 모델 선택기에서 **GPT-6.3 Astra · Standard** 또는 **GPT-6.3 Astra · Fast**를 고릅니다. 추론 강도는 따로 선택합니다. **Max**는 추론 강도이고 두 속도 항목은 같은 API 모델을 사용합니다.

![기본 설정](docs/settings.png)

Windows 시작 메뉴는 선택 사항입니다. 새로 설치할 때 `.\Install.cmd --shortcut`을 사용하면 프로젝트 선택창 바로가기를 추가합니다. 기존 바로가기는 업데이트 때 유지합니다. Windows용 `API in Codex.exe`는 설정창이고 `ApiInCodexHost.exe`는 Python 실행 도우미입니다. 공식 앱은 별도 설치된 프로그램을 사용합니다.

### API 창에서 속도 선택하기

업데이트 후에는 **API 전용 앱을 한 번 완전히 종료**한 뒤 일반 Codex의 로컬 채팅에서 `@API in Codex → Run`으로 다시 엽니다. 탭을 닫거나 창을 숨기면 기존 프로세스가 남을 수 있습니다. [Codex는 실행할 때 모델 목록을 읽습니다.](https://learn.chatgpt.com/docs/config-file/config-reference) 기존 프로필을 그대로 사용하세요. 새 프로필이나 처음 연 프로젝트에는 환영 화면과 폴더 신뢰 안내가 뜰 수 있습니다.

사용자 지정 공급자에서 번개 버튼이 안 보일 수 있어 API 전용 모델 목록에 속도별 항목을 표시합니다. Standard는 원래 모델 ID를 사용합니다. Fast를 고르면 플러그인이 동일한 모델 ID와 우선 처리 옵션을 전송합니다. [Astra 6.3](https://developers.openai.com/api/docs/models/gpt-6.3-astra)은 Standard와 Fast를 지원하며 같은 문맥 길이에서 Fast 단가는 Standard의 2배입니다. [Ultrafast](https://developers.openai.com/api/docs/guides/ultrafast-mode)는 GPT-6.2 Sol 등 지원 모델 중 Codex가 해당 속도를 제공하는 경우에만 표시합니다.

설정창에는 **로컬 API 프로필 전체에서 마지막으로 받은 응답**의 속도가 표시됩니다. `@API in Codex status`에서 요청한 속도는 `requestedTier`, 응답에 담긴 실제 속도는 `serviceTier`입니다. [Fast를 요청해도](https://developers.openai.com/api/docs/guides/fast-mode) 서버가 Standard로 처리할 수 있습니다. 서버가 정보를 보내지 않으면 미확인으로 표시합니다. 새 대화에는 마지막으로 선택한 모델이 적용될 수 있습니다.

## 로컬 API에서 원격 도구 쓰기

Windows에서 원격 프로젝트를 고르면 로컬 키가 있을 때 **Local API**가 먼저 선택됩니다. 새 채팅의 입력, 모델 선택, 이미지, 문맥 압축과 최종 답변은 이 PC의 Project API가 맡습니다. 도구가 필요할 때만 선택한 원격 채팅으로 작업 요청을 보냅니다. 원격의 일반 Codex가 요청을 받아 설치된 도우미를 실행합니다. 여기에 일반 Codex 사용량이 발생할 수 있습니다. 원격 컴퓨터에는 프로젝트 API 키가 필요 없습니다.

![로컬 API와 원격 도구](docs/linked.png)

1. 내 PC의 로컬 채팅에서 `@API in Codex → Change`를 열고 연결한 프로젝트를 선택한 다음 **Use project → Local API**로 이동합니다.
2. **Send tools via**에서 정확한 작업 폴더의 채팅을 고릅니다. 다른 기기와 제목이 겹치지 않는 전용 채팅을 권장합니다. 받는 기기에 플러그인 0.15.0 이상이 없으면 **Install tools**를 누르고 원격 창에서 설치 초안을 확인해 전송합니다. 완료 후 설정을 다시 엽니다.
3. **Run**을 누릅니다. API 전용 프로필에 해당 원격 폴더를 가리키는 로컬 프로젝트를 만들고 새 채팅을 엽니다. 공식 앱에서 폴더 신뢰를 요청하면 위치와 설정을 확인하세요. 공식 앱은 신뢰한 프로젝트의 도구 설정만 읽습니다. 이후 해당 프로젝트의 **기존 로컬 API 채팅**은 사이드바에서 다시 열 수 있습니다.
4. 예를 들어 “연결한 컴퓨터의 운영체제와 현재 작업 폴더를 확인해 줘”라고 요청합니다. 원격 도구를 쓰는 동안 전용 Remote 창을 열어 두세요. 원격 모델의 최종 도구 결과가 확인되면 로컬 대화에 답이 이어집니다.

**Auto-send read-only checks**를 선택하면 별도 Remote 창에서 시스템 정보, 폴더 목록, 짧은 텍스트 읽기, `pwd`, Python 버전 확인 요청만 자동으로 보냅니다. 이 옵션을 끄거나 다른 명령을 실행할 때는 원격 창에 표시된 초안을 검토하고 **Send**를 직접 누릅니다. 권한 요청도 직접 확인합니다. 시간 초과나 출력 누락 시 원격 채팅과 실제 작업 상태부터 확인하세요. 전송이 끝난 명령은 로컬 대기를 중단해도 실행될 수 있습니다.

**데이터와 제약** · 전용 프로젝트는 `~/.api-in-codex/linked` 아래에 안내 파일과 프로젝트 전용 [MCP 설정](https://learn.chatgpt.com/docs/config-file/config-reference)을 둡니다. 원격 저장소를 복제하거나 동기화하지 않습니다. 일반 로컬 프로젝트의 셸 설정은 유지합니다. 원격 채팅에 전달한 도구 입력과 결과는 해당 대화에도 남고 결과는 로컬 프로젝트 API로 전달됩니다. 개인 자료나 비밀값을 요청에 넣지 마세요. 프로젝트를 바꾸거나 연결이 끊기면 작업을 중단합니다. SSH, 새 페어링, 별도 수신 포트나 상시 서비스가 없습니다.

이 기능은 Windows에서 실험적으로 제공됩니다. 공식 딥링크로 채팅을 열고 접근성 API로 별도 Remote 창의 제목, 전송 전 전체 초안과 해당 요청 번호의 출력만 대조합니다. 키 입력, 클립보드, 스크린샷, 권한 승인 자동화는 하지 않습니다. 수신 기기는 현재 대화와 폴더, 요청 시간과 중복 실행을 확인합니다. 출력의 검사값은 복사 오류를 검출하며 발신 인증을 대신하지 않습니다. 한 번에 원격 작업 한 건을 처리하고 짧은 텍스트 결과만 받습니다. 파일 조회는 UTF-8 일반 파일을 지원합니다. 원격 창이 다른 대화로 바뀌거나 결과가 잘리면 원격 도구가 중단될 수 있습니다.

## 원격 서버의 API 키를 쓰는 방식

이전 방식은 **New chat**과 **Existing chat**에 남아 있습니다. 이 두 탭을 쓸 때만 다음 키 등록 절차가 필요합니다.

### 원격 기기 처음 등록하기

받을 기기를 내가 소유하고, 기본 Codex에 로그인했으며, 이 PC와 이미 [Codex Remote](https://learn.chatgpt.com/docs/remote-connections)로 연결한 상태에서 시작합니다. **이미 키가 있는 기기는 건너뛰세요.** 연결된 기기별로 한 번만 진행합니다.

| 상황 | 받는 기기에서 설정 | 등록에 필요한 수동 Send |
| --- | --- | --- |
| 받는 기기에 직접 설치 가능 | 새로 받은 저장소에서 Windows는 `.\Install.cmd --receive`, Linux와 Mac은 `python3 -I -B install.py install-receiver` | 초대가 목록에 나타나면 승인 후 한 번 |
| 일반 설치를 이미 끝냄 | 그 기기의 채팅에서 `@API in Codex remote prepare`를 보냅니다. | 준비 요청 한 번과 승인 후 한 번 |
| 로컬에서 원격 설치까지 요청 | **Change → 원격 프로젝트 → Use project → Device setup → Prepare device**에서 설치 초안을 확인하고 보냅니다. | 설치 요청 한 번과 승인 후 한 번 |

**Receive 모드**는 키가 없는 경우에만 전용 폴더에 일반 Codex 설정 대화를 한 건 만듭니다. 이때 수신 기기의 일반 Codex 사용량이 발생합니다. 기존 프로젝트 대화는 수정하지 않습니다. 설정 대화의 제목에 45분간 유효한 공개 정보를 넣고, 수신 기기의 설치 출력에는 별도로 확인 번호를 표시합니다. 일반 설치, 업데이트, 검증은 이 준비 동작을 실행하지 않습니다.

1. 키를 보낼 PC에서 `@API in Codex`를 열고 **Change → 원격 프로젝트 → Use project → Device setup**으로 이동합니다. **Refresh**로 동기화된 초대를 확인합니다. 초대가 보이면 바로 **Review device**로 진행합니다.
2. 동기화가 늦거나 설치가 필요하면 **Prepare device**를 누릅니다. Windows에서는 선택한 채팅에 초안이 열립니다. **Send**를 누르고 공개 응답이 나온 창을 열어 두세요. 설정창이 열려 있는 동안 최대 4분간 별도 원격 창에서 해당 요청의 공개 코드만 찾습니다. 요청과 기기, 대화 ID, 유효 시간, 수신 증명을 확인한 후 검토 버튼을 표시합니다. **Close setup**을 누르면 확인을 중지합니다.
3. **Review device**에서 수신 기기에 표시된 번호 네 묶음과 비교합니다. 내가 준비한 기기와 번호가 모두 맞을 때만 승인합니다. 자동으로 열린 등록 대화에서 암호화된 초안을 확인하고 **Send**를 한 번 누릅니다. 상대 기기의 저장 완료 응답을 확인합니다.
4. 자동 읽기가 실패하면 공개 응답을 보이게 한 후 **Refresh**를 누르거나 **Other options**에서 `AIC1R_` 공개 응답만 붙여 넣을 수 있습니다. **Use a setup chat**은 별도 채팅으로 초대를 요청합니다. **Install only**는 키 없이 설치합니다. Mac은 동기화된 초대로 등록합니다.

![기기 승인](docs/share-key.png)

![Windows에서 공개 응답 자동 확인](docs/matched.png)

Windows에서 로컬 채팅에 `@API in Codex receipts`를 보내면 별도 원격 창에 표시된 최근 요청 내역을 최대 두 건 읽습니다. 이 명령 자체는 프로젝트 API를 호출하지 않습니다. 열린 대화가 바뀔 수 있어 기기와 채팅을 함께 확인하세요. 화면에 표시된 내역은 참고용이며 실제 요금은 API 사용량에서 확인합니다.

읽기 기능은 Windows 접근성 API로 공식 앱 패키지와 별도 원격 프로필을 확인합니다. 클릭, 입력, 클립보드, 화면 캡처를 사용하지 않으며 대화 본문을 저장하지 않습니다. 화면에서 사라진 내용이나 예상 형식과 다른 응답은 읽지 못할 수 있습니다.

**키 보호**에 [libsodium](https://www.nuget.org/packages/libsodium/1.0.22)을 사용합니다. 처음 필요할 때 패키지와 바이너리의 해시를 확인한 후 사용합니다. 등록 초안의 암호문은 앱과 링크 기록에 남을 수 있습니다. 기존 키는 덮어쓰지 않으며, 잘못된 대화·만료·재사용을 거부합니다. Windows는 DPAPI를 사용합니다. Linux와 Mac은 암호화된 설정과 별도로 사용자 전용 `~/.config/api-in-codex/local.wrap` 파일을 저장합니다.

같은 OS 계정과 관리자는 저장된 키를 사용할 수 있습니다. 승인한 기기는 독립된 복사본을 가지며 다른 기기에 복사할 때도 소유자의 승인이 필요합니다. 연결 해제나 앱 삭제로 복사본이 폐기되지 않습니다. 분실 시 OpenAI에서 원래 키를 폐기하거나 교체하세요. 키 평문을 채팅, 링크, 셸 명령, 프로젝트 파일에 넣지 마세요.

### 원격 서버 API로 작업하기

![원격 프로젝트 선택](docs/remote.png)

1. 내 PC의 로컬 채팅에서 `@API in Codex`를 열고 **Change**에서 기기 표시와 프로젝트 경로를 확인한 뒤 **Use project**를 누릅니다. 원격 채팅에서 플러그인을 실행하면 명령은 그 기기에서 실행됩니다. 로컬에서 **Change** 검색창에 공식 앱의 **채팅 링크 복사** 결과를 붙여 넣고 Enter를 누르면 해당 대화를 바로 선택할 수 있습니다.
2. **New chat → Run**을 선택합니다. **Send request via**에 표시된 대화에서 새 채팅 생성 요청을 전송합니다. 반환된 링크를 열고 활성화 초안 아래에 첫 질문을 붙여 보냅니다. 기존 대화가 하나도 없으면 공식 앱에서 먼저 그 프로젝트의 채팅을 하나 만드세요.
3. 기존 대화를 이용하려면 **Existing chat**을 고릅니다. **Run here**는 API 활성화 초안을 준비합니다. 첫 요청과 함께 보내세요. **Open**은 그 대화를 그대로 엽니다. 이미 활성화한 대화는 **Open**으로 이어 쓸 수 있습니다.
4. 활성화 이후에는 플러그인 이름 없이 텍스트로 요청합니다. `API off`로 중지합니다. 상태는 대화 ID와 실제 폴더에 연결됩니다. 창을 닫아도 유지되며 다른 기기에서 같은 대화를 열 때도 적용될 수 있습니다.
5. **API speed**에서 원격 API 작업의 Standard 또는 Fast를 선택해 활성화 초안에 반영합니다. **Open**은 이전 설정을 유지합니다. 대화 중에 `@API in Codex remote fast` 또는 `@API in Codex remote standard`로 속도를 바꾸면 API 문맥이 이어집니다. 원격 Codex 자체의 속도 설정은 전달을 담당하는 모델에 적용됩니다.

![원격 새 채팅](docs/remote-chats.png)

Windows는 별도 원격 창을 처음 한 번 실행한 후 재사용합니다. 기존 Remote의 기기 ID와 대화 ID를 함께 사용합니다. 기기 ID만으로 새 채팅을 열면 마지막 기기가 선택될 수 있어 이 경로를 사용하지 않습니다. 딥링크의 초안은 직접 보내야 합니다. `codex queue`는 로컬 또는 별도 서버 주소를 사용하며, 기존 Remote 기기 ID를 주소로 받지 않습니다. SSH, 별도 페어링, 외부 중계 서버, 상시 실행 훅은 사용하지 않습니다.

**원격은 텍스트 전달 방식입니다.** 원래 원격 모델이 먼저 입력을 보고 `remote-next`를 호출합니다. 프로젝트 API가 원격 CLI 작업과 그 세션의 이전 문맥을 처리합니다. 기존 채팅 전체, 이미지 첨부, 바깥 대화의 압축은 자동 전달되지 않습니다. 바깥 모델이 전달을 생략할 수 있으니 요청 수와 참조값을 확인하세요. HTTP 200과 짧은 참조값은 요청 성공 확인에 사용하며 실제 청구 금액은 OpenAI 사용량에서 확인합니다.

| 원격 채팅 명령 | 동작 |
| --- | --- |
| `@API in Codex remote status` | 버전, 키 유무, 활성화 상태, 직전 성공 내역을 확인합니다. |
| `@API in Codex remote diagnose` | 폴더, CLI 시작·재개, TLS를 점검합니다. 프로젝트 API 호출은 없습니다. |
| `@API in Codex remote check` | 빈 임시 폴더에서 유료 프로젝트 API 요청 한 건을 검증합니다. |
| `@API in Codex remote new` | 새 원격 대화 링크를 만듭니다. |
| `@API in Codex remote on` | 현재 대화의 텍스트 전달을 켭니다. |
| `@API in Codex remote run 테스트 검토` | 읽기 전용으로 작업합니다. |
| `@API in Codex remote edit 실패한 테스트 수정` | 현재 권한 안에서 작업 폴더를 수정합니다. |
| `@API in Codex remote reset` | 다음 API 작업의 문맥을 새로 시작합니다. 이전 파일은 남습니다. |

서버에는 GUI가 필요 없습니다. 일반 설치만 하려면 Windows는 `.\Install.cmd --no-open`, Linux는 Python 3.10 이상에서 `python3 -I -B install.py install-quiet`를 사용하세요. `python3 -I -B install.py verify`로 확인합니다. Linux에서는 도구 실행에 필요한 `bwrap`을 포함한 전체 Codex CLI를 설치하세요. 개인 터미널에서 Windows는 `.\Install.cmd --server-key`, Linux와 Mac은 `python3 -I -B install.py server-key`로 직접 입력할 수도 있습니다. 해당 실행에만 전달한 `API_IN_CODEX_SERVER_KEY`가 있으면 저장 키보다 우선합니다.

## 로컬 대화 이어 쓰기와 비용

![이전 대화](docs/chats.png)

- **Chats**를 열면 선택한 프로젝트의 기본·API 프로필 기록을 함께 표시합니다. 평소에는 목록 갱신을 중지합니다. **Open original**은 원래 대화를 엽니다. **Fork to API**와 **Fork to Codex**는 완료된 마지막 턴까지 새 ID로 분기합니다. 같은 파일을 동시에 수정하지 마세요.
- Windows에서 일반 대화를 API로 포크할 때 **Return a new Codex chat when the API window closes**가 기본으로 켜져 있습니다. API 대화에 추가 메시지가 있을 때만 새 일반 채팅으로 돌아갑니다. 탭 하나를 닫는 동작은 복귀 신호가 아닙니다. 새 API 채팅과 Mac은 수동 포크를 사용합니다.
- 목록이 비어 있으면 기기, 계정, 워크스페이스, 실제 폴더, Git 작업 트리와 보관 여부를 확인하세요. **Refresh**는 로컬 기록을 다시 탐색합니다. 원격 목록은 이 PC에 동기화된 색인만 읽습니다. 누락된 대화는 **Existing chat**에서 기기 정보가 든 전체 링크를 붙여 넣으세요.
- 새 API 프로필은 Astra 6.3, Max, Standard로 시작하며 이후에는 공식 앱에서 고른 설정을 따릅니다. 모델과 속도는 프로젝트 권한에 따릅니다. 대화 기록, 도구 결과, 이미지, 압축, 재시도에도 비용이 발생할 수 있습니다. 압축된 문맥은 원래 기록과 다를 수 있습니다.

## Mac과 업데이트

Mac은 Python 3.11 이상과 공식 앱이 필요합니다. `python3 -I -B install.py install`로 설치합니다. AppKit 설정창은 실험 단계입니다. WSL의 Darling에서 Intel Mac용 Python, Codex CLI, 플러그인 설치와 창 표시를 검사했습니다. 공식 Mac 앱은 이 환경에 `Intents.framework`가 없어 끝까지 실행되지 않았습니다. 실제 Mac과 Apple Silicon에서의 동작은 아직 확인하지 못했습니다.

로컬 명령은 `@API in Codex run`, `chats`, `status`, `diagnose`, `update`입니다. 두 프로필은 로그인과 채팅 기록을 분리합니다. 공식 앱의 별도 프로필 실행과 원격 색인 형식은 버전에 따라 달라질 수 있습니다. 제거는 Windows에서 `.\Install.cmd --remove`, 다른 기기에서 `python3 -I -B install.py remove`를 사용합니다. 저장한 키와 대화는 남습니다.
