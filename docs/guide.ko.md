# [API in Codex](../README.ko.md) · 사용법

[English](guide.md)

## 1. API 창 열기

로컬 채팅에서 `@API in Codex`를 선택하세요. [프로젝트](projects.png)를 확인하고 [API 키](https://platform.openai.com/api-keys)는 설정창의 **Project key**에만 입력하세요.

처음에는 **Save and run**, 다음부터는 [**Run**](settings.png)을 누르세요.

<img src="first-run.png" width="412" alt="Atlas 프로젝트의 설정창에서 키 입력을 마치고 Save and run을 누르기 직전의 화면">

## 2. 모델 선택하기

입력창 오른쪽 아래의 **모델명**을 누르고, 팝업에서 **모델명**을 한 번 더 누르세요. 슬라이더는 추론 강도(화면의 **Medium**)를 조절합니다.

<img src="model-controls.png" width="380" alt="① 입력창의 모델명을 누르고 ② 추론 강도 아래의 모델명을 다시 누르세요."> <img src="model-picker.ko.png" width="380" alt="③ 모델 목록에서 6.3 Astra · Memoryless를 선택하세요.">

- **Standard**와 **Fast**는 대화 기록과 도구를 사용합니다. Fast는 요금이 더 높을 수 있습니다.
- **Memoryless**는 이전 대화나 도구 없이 이번 메시지와 지원되는 첨부만 보냅니다.

<img src="memoryless.ko.png" width="764" alt="왼쪽 아래에 Project API, 입력창 오른쪽 아래에 6.3 Astra · Memoryless가 표시된 Codex 창">

> **일반 모드로 돌아갈 때**는 새 채팅을 여세요. 같은 채팅을 이어 쓰면 저장된 Memoryless 대화도 다시 전송될 수 있습니다.

## 3. 대화 이어가기

**Continue**에서 대화를 고르세요. **Fork to API** 또는 **Fork to Codex**를 누르면 원본은 그대로 두고 다른 창에서 복사본을 엽니다.

<a href="chats.png"><img src="fork-to-api.png" width="380" alt="Codex 대화를 선택하고 Fork to API로 복사하는 화면"></a> <a href="api.png"><img src="fork-to-codex.png" width="380" alt="API 대화를 선택하고 Fork to Codex로 복사하는 화면"></a>

자동 복귀하려면 **Return as a new Codex chat**을 켜 두세요. 답변이 끝나면 Windows에서는 API 창을 모두 닫고, Mac에서는 **⌘Q**로 API 앱을 종료하세요.
