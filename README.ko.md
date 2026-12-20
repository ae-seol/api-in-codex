# <img src="plugins/api-in-codex/assets/app.svg" width="42" align="absmiddle" alt=""> API in Codex

[![Version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fae-seol%2Fapi-in-codex%2Fmain%2Fplugins%2Fapi-in-codex%2F.codex-plugin%2Fplugin.json&query=%24.version&prefix=v&label=version&color=2563eb)](plugins/api-in-codex/.codex-plugin/plugin.json)
[![Download ZIP](https://img.shields.io/badge/Download-ZIP-16834a?logo=github&logoColor=white)](https://github.com/ae-seol/api-in-codex/archive/refs/heads/main.zip)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy_Me_a_Coffee-FFDD00?logo=buymeacoffee&logoColor=181818)](https://buymeacoffee.com/ae_seol)

내 OpenAI API 키로 돌아가는 Codex 쌍둥이입니다. 같은 데스크톱 앱의 별도 창에서 열리고, API 사용료는 구독과 별도로 청구됩니다.

**로컬 Codex 프로젝트만 지원합니다.** Remote는 아직 사용할 수 없습니다.

**Codex에 다음 한 줄을 보내세요**

```text
Install https://github.com/ae-seol/api-in-codex
```

그다음부터는 궁금한 걸 Codex에 물어보세요. 키는 **설정창 → Project key**에만 입력하세요.

[![오른쪽 로컬 Codex 대화를 왼쪽 API 창에서 이어서 3D 지도를 여는 모습](https://raw.githubusercontent.com/ae-seol/api-in-codex/4cca3f960c0e2769f26a44e0be183bcf2d54c87d/preview.webp)](https://github.com/ae-seol/api-in-codex/raw/4cca3f960c0e2769f26a44e0be183bcf2d54c87d/api-in-codex.mp4)

테스트 키와 모의 응답을 사용한 Windows 데모입니다. [1080p 영상 다운로드](https://github.com/ae-seol/api-in-codex/raw/4cca3f960c0e2769f26a44e0be183bcf2d54c87d/api-in-codex.mp4)

- **일반 모드**는 Codex 지침, 도구, 대화 기록을 함께 사용해 짧은 질문도 입력 토큰이 늘어날 수 있습니다.
- **Memoryless**는 Codex 화면 그대로 이번 메시지와 지원되는 첨부만 API에 보냅니다. 이전 대화나 도구 없이 채팅하려면 모델 목록에서 **Memoryless**를 고르세요.

**대화는 Codex에 저장됩니다.** 일반 모드로 돌아가면 Memoryless에서 나눈 대화도 다시 전송될 수 있습니다. 분리하려면 새 채팅을 여세요.

[English](README.md) · [사용 안내](docs/guide.ko.md)
