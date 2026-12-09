# THE FIT AI 서버 실행 가이드

## 1. 개발 환경

| 항목 | 기술 |
| --- | --- |
| Language | Python 3.11 |
| Framework | FastAPI |
| ASGI Server | Uvicorn |
| Virtual Environment | venv |
| Package Manager | pip |
| IDE | VS Code |
| OS | Windows / macOS |

## 2. 사전 준비

- Python 3.11 설치
- VS Code 설치
- VS Code Python 확장 프로그램 설치

### 2.1. Python 버전 확인

**Windows (PowerShell)**

```powershell
python --version
py -0p
```

**macOS (Terminal)**

```bash
python3 --version
python3.11 --version
```

## 3. 초기 개발 환경 설정

최초 레포지토리 클론 시 1회 진행한다. 모든 명령어는 프로젝트 루트 디렉토리에서 실행한다.

### 3.1. 가상환경 생성

**Windows (PowerShell)**

```powershell
py -3.11 -m venv .venv
```

**macOS (Terminal)**

```bash
python3.11 -m venv .venv
```

### 3.2. 가상환경 활성화

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows (Git Bash)**

```bash
source .venv/Scripts/activate
```

**macOS (Terminal)**

```bash
source .venv/bin/activate
```

가상환경이 정상적으로 활성화되면 터미널 앞에 `(.venv)`가 표시된다.

가상환경 활성화 이후에는 운영체제와 관계없이 `python` 명령어를 사용한다.

```bash
python --version
```

### 3.3. Python 인터프리터 설정

VS Code에서 다음 순서로 설정한다.

1. 명령 팔레트 실행
   - Windows: `Ctrl + Shift + P`
   - macOS: `Cmd + Shift + P`
2. `Python: Select Interpreter` 검색
3. 프로젝트의 `.venv` 인터프리터 선택

| OS | 인터프리터 경로 |
| --- | --- |
| Windows | `.venv/Scripts/python.exe` |
| macOS | `.venv/bin/python` |

### 3.4. 의존성 설치

**공통**

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3.5. 환경변수 설정

`.env.example` 파일을 복사하여 `.env` 파일을 생성한다.

**Windows (PowerShell)**

```powershell
Copy-Item .env.example .env
```

**macOS (Terminal) / Git Bash**

```bash
cp .env.example .env
```

필요한 환경변수는 `.env` 파일에 설정한다.

> `.env`에는 API Key 등 민감한 정보가 포함될 수 있으므로 Git에 커밋하지 않는다.

## 4. 서버 실행

프로젝트 루트 디렉토리에서 가상환경을 활성화한 후 서버를 실행한다.

### 4.1. Windows (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

### 4.2. macOS (Terminal)

```bash
source .venv/bin/activate
python -m uvicorn app.main:app --reload
```

### 4.3. 실행 옵션

| 옵션 | 설명 |
| --- | --- |
| `app.main:app` | `app/main.py`에 선언된 FastAPI 객체 |
| `--reload` | 소스 코드 변경 시 서버 자동 재시작 |
| `--host` | 서버 바인딩 주소 지정 |
| `--port` | 서버 포트 지정 |

기본 실행 주소는 `127.0.0.1:8000`이다.

**포트 변경**

```bash
python -m uvicorn app.main:app --reload --port 8001
```

**외부 접근 허용**

```bash
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

외부 접근 허용 옵션은 다른 기기 또는 컨테이너에서 AI 서버에 접근해야 하는 경우 사용한다. 신뢰할 수 있는 개발 네트워크에서만 사용한다.

### 4.4. 정상 실행 로그

```text
INFO: Uvicorn running on http://127.0.0.1:8000
INFO: Started reloader process
INFO: Started server process
INFO: Waiting for application startup.
INFO: Application startup complete.
```

## 5. 서버 실행 확인

| 구분 | URL |
| --- | --- |
| Swagger UI | http://127.0.0.1:8000/docs |
| ReDoc | http://127.0.0.1:8000/redoc |
| Health Check | http://127.0.0.1:8000/health |

### 5.1. Health Check

**Windows (PowerShell)**

```powershell
curl.exe http://127.0.0.1:8000/health
```

**macOS (Terminal)**

```bash
curl http://127.0.0.1:8000/health
```

**정상 응답**

```json
{
  "status": "UP"
}
```

## 6. 서버 종료

서버가 실행 중인 터미널에서 다음 단축키를 입력한다.

**Windows / macOS 공통**

```text
Ctrl + C
```

가상환경을 비활성화하려면 다음 명령어를 실행한다.

```bash
deactivate
```

## 7. 의존성 관리

### 7.1. 신규 라이브러리 설치

```bash
python -m pip install <패키지명>
```

### 7.2. 의존성 파일 갱신

```bash
python -m pip freeze > requirements.txt
```

변경된 `requirements.txt`는 Git에 커밋하여 팀원들과 공유한다.

운영체제 또는 GPU 환경에 종속적인 패키지가 포함되는 경우 Windows와 macOS에서의 설치 호환성을 확인한 후 반영한다.

### 7.3. 변경된 의존성 설치

다른 팀원이 의존성을 추가하거나 변경한 경우 다음 명령어를 실행한다.

```bash
python -m pip install -r requirements.txt
```

## 8. 트러블슈팅

### 8.1. 가상환경 활성화 오류 (Windows)

PowerShell 실행 정책으로 인해 가상환경 활성화가 제한되는 경우 다음 명령어를 실행한다.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

이후 가상환경을 다시 활성화한다.

```powershell
.\.venv\Scripts\Activate.ps1
```

해당 실행 정책은 현재 PowerShell 세션에만 적용된다.

### 8.2. Python 명령어 인식 오류 (macOS)

```text
zsh: command not found: python3.11
```

Python 3.11 설치 여부를 확인한다.

Homebrew가 설치되어 있다면 다음 명령어로 Python 3.11을 설치할 수 있다.

```bash
brew install python@3.11
```

설치 이후 버전을 확인한다.

```bash
python3.11 --version
```

### 8.3. FastAPI 객체 로딩 오류

```text
ERROR: Error loading ASGI app.
Attribute "app" not found in module "app.main".
```

`app/main.py`에 FastAPI 객체가 선언되어 있는지 확인한다.

```python
from fastapi import FastAPI

app = FastAPI()
```

또한 프로젝트 루트 디렉토리에서 서버를 실행했는지 확인한다.

### 8.4. 라이브러리 설치 오류

```text
ModuleNotFoundError
```

가상환경 활성화 여부 및 의존성 설치 여부를 확인한다.

```bash
python -m pip install -r requirements.txt
```

### 8.5. 포트 충돌

8000번 포트를 다른 프로세스에서 사용 중인 경우 해당 프로세스를 확인한다.

**Windows (PowerShell)**

```powershell
netstat -ano | findstr :8000
```

**macOS (Terminal)**

```bash
lsof -i :8000
```

해당 프로세스를 종료하거나 다른 포트로 서버를 실행한다.

```bash
python -m uvicorn app.main:app --reload --port 8001
```

## 9. 개발 시 유의사항

- `.venv` 디렉토리는 Git에 커밋하지 않는다.
- 가상환경은 운영체제별로 각자의 로컬 환경에서 생성한다.
- `.env` 파일은 Git에 커밋하지 않는다.
- 환경변수 추가 시 `.env.example`에도 항목을 추가한다.
- 의존성 변경 시 `requirements.txt`를 갱신한다.
- 운영체제별 라이브러리 호환성을 확인한다.
- `--reload` 옵션은 로컬 개발 환경에서만 사용한다.
- 팀원 간 Python 버전을 통일한다.
## 무신사 상품 수동 등록

저장한 상품 HTML을 다른 로컬 환경에서 등록하는 절차는 [무신사 상품 등록 가이드](docs/musinsa-local-import.md)를 참고한다.
