# 저장한 무신사 HTML로 로컬 상품 등록하기

**HTML 준비 → 스타일 검수 → 등록 미리보기 → 실제 저장**

> **기존 환경에서 새 상품을 추가할 때는 2단계부터 진행한다.** 로컬 DB에 Flyway V5가 적용되어 있고 AWS 프로필에 로그인된 상태라면 1단계는 건너뛴다.

## 1. 새 PC에서 한 번 준비

| 항목 | 준비할 것 |
| --- | --- |
| 저장소 | `THE_FIT_AI`와 `THE_FIT`을 같은 상위 폴더에 둔다. 백엔드는 Flyway V5가 포함된 버전을 사용한다. |
| Python | [README](../README.md)를 따라 Python 3.11 가상환경에 의존성을 설치하고 활성화한다. |
| CLI | `mysql --version`, `aws --version`이 실행되는지 확인한다. |
| 로컬 DB | `THE_FIT/infra/.env.example`을 참고해 `.env`를 만들고, `THE_FIT/infra`에서 `docker compose up -d`를 실행한다. |
| AWS | 업로드 권한이 있는 개발 버킷과 리전을 준비한다. `aws sts get-caller-identity --profile thefit`로 예시 프로필의 로그인 상태를 확인한다. |

`THE_FIT/backend`에서 백엔드를 실행하면 Flyway 마이그레이션이 적용된다.

| 환경 | 실행 명령 |
| --- | --- |
| Windows | `.\mvnw.cmd spring-boot:run` |
| macOS | `./mvnw spring-boot:run` |

## 2. HTML에서 배치 만들기

**이 단계부터 명령은 모두 `THE_FIT_AI` 루트에서 실행한다.**

| 등록할 대상 | 준비 방법 |
| --- | --- |
| 기존 HTML | Git에서 제외된 `html/` 폴더를 다른 PC로 복사한다. |
| 새 상품 HTML | 상품 상세 페이지의 `.html` 또는 `.htm` 파일을 별도 폴더에 모은다. |
| 이미 검수한 배치 | `products.json`과 `styles.csv`를 복사하고 4단계부터 진행한다. |

아래 명령의 `html`은 입력 폴더다. 새 상품만 등록하려면 새 HTML 폴더로 바꾼다. 두 번째 경로에는 새 배치 폴더를 지정한다. 입력 폴더의 하위 폴더도 읽는다.

```powershell
python -m app.register_musinsa_batch prepare html html/batches/first-import
```

## 3. 스타일 검수하기

| 생성 파일 | 할 일 |
| --- | --- |
| `products.json` | 상품 기본 정보와 설명·핏·기장·넥라인·소재가 들어 있다. |
| `styles.csv` | `suggested_style`과 `evidence`를 보고 모든 행의 `approved_style`을 채운다. |

- **허용 스타일** · 베이직/미니멀, 캐주얼, 스트리트, 클래식/포멀, 스포티, 페미닌
- 자동 후보가 비어 있으면 상품을 확인해 직접 선택한다.
- CSV 헤더와 상품 ID를 유지하고 UTF-8로 저장한다.

## 4. 등록 미리보기

- `YOUR_DEV_BUCKET`을 실제 개발 버킷명으로 바꾼다. 배치 경로, AWS 프로필, 리전도 환경에 맞춘다.
- 등록 명령은 `--db-env`에 지정한 파일의 DB 설정으로 `127.0.0.1`에 접속한다. 갤러리 이미지 다운로드와 S3 업로드에는 인터넷 연결이 필요하다.

```powershell
python -m app.register_musinsa_batch register html/batches/first-import --db-env ../THE_FIT/infra/.env --bucket YOUR_DEV_BUCKET --profile thefit --region ap-southeast-2
```

> **미리보기에서도 `collected_products` 저장과 S3 업로드는 실제로 실행된다.** `products`와 `product_images`에 대한 변경만 롤백한다.

출력에서 **신규 등록 건수**, **기존 상품 갱신 건수**, **`Skipped` 목록**을 확인한다. 카테고리 매핑이나 대표 이미지가 없는 상품, 이미 등록돼 채울 속성이 없는 상품은 `Skipped`에 표시될 수 있다.

## 5. 실제 저장

미리보기 결과를 확인했으면 아래 명령을 실행한다.

```powershell
python -m app.register_musinsa_batch register html/batches/first-import --db-env ../THE_FIT/infra/.env --bucket YOUR_DEV_BUCKET --profile thefit --region ap-southeast-2 --apply
```

- **`Committed`** 요약에서 저장 건수를 확인한다.
- 같은 배치를 다시 실행하면 기록된 갤러리 키를 재사용하고, 기존 상품에서는 비어 있는 속성만 채운다.

### 등록한 상품 조회

쿼리의 `1457560`을 확인할 무신사 상품번호로 바꾼다. `display_order = 0`은 대표 이미지이고, `image_url`에는 S3 객체 키가 저장된다.

```sql
SELECT p.product_id, p.product_name, p.description, p.fit, p.length,
       p.neckline, p.material, pi.image_url
FROM products AS p
JOIN product_images AS pi ON pi.product_id = p.product_id
WHERE pi.display_order = 0 AND pi.image_url LIKE 'musinsa/1457560/%';
```

## 오류가 나오면

| 오류 | 확인할 것 |
| --- | --- |
| `Unknown column` | 등록에 사용한 DB에 Flyway V5가 적용됐는지 확인한다. |
| `Can't connect` | Compose에서 MySQL 실행 상태와 `DB_PORT`를 확인한다. 실행 환경에서 로컬 접속이 제한되면 일반 PowerShell 또는 터미널에서 실행한다. |
| `Lock wait timeout` | DBeaver 등에서 열려 있는 트랜잭션을 확인하고, 해당 작업을 커밋하거나 롤백한 뒤 재시도한다. |
| `Invalid or duplicate approved style row` | CSV의 누락된 승인값, 허용값과 다른 표기, 중복 상품 ID를 확인한다. |
| S3 업로드 오류 | 프로필 로그인, 버킷명, 리전, 업로드 권한을 확인한다. 해결 후 같은 배치 명령을 다시 실행하면 기록된 키는 재사용한다. |
