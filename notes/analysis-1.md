# 문제 1 상품 목록이 느리다 — 원인 분석

코드는 고치지 않았다. 근거는 코드(파일:줄), `harness/CONTRACT-1.md` 「재현」 표, 켜 둔 서버의 `?sql=1` 쿼리 패턴이다.

## 1. 요청이 지나가는 길

1. 주소: `/products/` → `views.product_list` (`catalog/urls.py:9`)
2. 뷰: 판매 중인 상품을 `종류 표시 순서, 상품명`으로 정렬해 넘긴다. 연결 데이터를 미리 읽지 않는다 (`catalog/views.py:29-34`). 종류 칸은 `category_nav()` 쿼리 1번이다 (`views.py:9-13`).
3. 템플릿: 행마다 관계 데이터를 4곳에서 읽는다 (`templates/catalog/product_list.html:17-28`)
4. 모델: 계산 속성이 부를 때마다 새 쿼리를 낸다 (`catalog/models.py:51-72`)

## 2. 원인

행마다 쿼리가 따로 나간다(N+1 쿼리). 상품 1개에 5번이다.

| 화면의 값 | 템플릿 | 쿼리가 나는 곳 | 상품 1개당 |
|---|---|---|---|
| 종류 | `product_list.html:20` `product.category.name` | 뷰에 `select_related`가 없다 (`views.py:29`) | 1 |
| 주요 재료 | `product_list.html:23` | `models.py:54` `self.ingredients.order_by("name")` | 1 |
| 재고 | `product_list.html:24` | `models.py:62` `filter(...).aggregate(...)` | 1 |
| 평균 별점 | `product_list.html:27`에서 **두 번** 부른다(class 판단, 글자 출력) | `models.py:68` `filter(...).aggregate(...)` | 2 |

### 계산한 쿼리 수와 잰 숫자

- 전체 목록: 5 × 상품 수 + 2(상품 목록 1, 종류 칸 1)
- 종류별 목록: 5 × 상품 수 + 3(위 2개 + 고른 종류 조회 1, `views.py:33`)

| 화면 | 상품 수 | 계산 | 잰 값 |
|---|---|---|---|
| 케이크 | 20 | 103 | 103 |
| 식빵·하드빵 | 120 | 603 | 603 |
| 전체 | 600 | 3,002 | 3,002 |

`?sql=1` 패턴(전체): 리뷰 집계 1,200 · 종류 600 · 재료 600 · 재고 집계 600 · 상품 1 · 종류 칸 1.

## 3. 고치는 방법 두 가지

둘 다 `select_related("category")`로 종류를 상품과 함께 읽는다.

| | 방법 A: 미리 읽고(prefetch) 파이썬에서 계산 | 방법 B: DB가 계산(서브쿼리 annotate) |
|---|---|---|
| 뷰 | 재료 · 재고(매장 포함) · 리뷰를 `prefetch_related` | 재고 합 · 별점 합 · 리뷰 수를 `Subquery`로 붙이고 재료만 prefetch |
| 모델 | 속성 3개가 `.all()` 결과를 파이썬에서 거르고 정렬·합산 | 속성 2개가 붙여 온 값이 있으면 그것을, 없으면 지금처럼 쿼리(길이 두 갈래) |
| 바꾸는 파일 | `catalog/views.py` · `catalog/models.py` (2개) | `catalog/views.py` · `catalog/models.py` (2개) |
| 예상 쿼리 수(계산, 측정 아님) | 전체 5 · 종류별 6 | 전체 3 · 종류별 4 |
| 장점 | 규칙(영업 매장 · 숨김 제외 · 반올림)이 모델 한 곳에 그대로 남는다 | 읽어 오는 데이터가 적다 |
| 단점 | 목록 상품의 리뷰를 모두 메모리로 읽는다 | SQL이 복잡하다. 합계를 JOIN으로 만들면 값이 부풀어서 서브쿼리가 필요하다. 속성 이름과 같은 이름으로는 annotate할 수 없다 |

**추천: 방법 A.** 파일 수는 같고, 코드 갈래가 늘지 않아 화면 값이 달라질 위험이 작다. 재현 테스트 G1의 조건(상품 수와 무관, 8개 이하)도 계산상 만족한다.

파일 수만 보면 뷰와 템플릿만 바꾸는 길도 2개지만, R3~R5 계산을 뷰나 템플릿에 한 번 더 써야 해서 뺐다. 뷰 1개만 바꿔서는 속성의 `.filter()`가 prefetch 결과를 쓰지 않아 해결되지 않는다.

### 방법 A에서 지킬 점

- 재고: `is_open`인 매장만 더한다(R4). 매장은 `Prefetch("stocks", queryset=Stock.objects.select_related("store"))`로 함께 읽어야 다시 N+1이 되지 않는다.
- 별점: `is_hidden` 리뷰를 뺀다. `ROUND_HALF_UP`은 그대로 둔다(R5).
- 재료: 파이썬 정렬(코드 포인트 순)은 지금의 SQLite 기본 정렬과 같은 순서다(R3).
- 화면 결과를 캐시하지 않고, 페이지를 나누지 않는다(제약 1 · 2, R7).

## 4. 범위

- 수정 파일: `catalog/models.py` · `catalog/views.py`
- 건드리지 않을 파일: `templates/` · `catalog/shop_views.py` · `catalog/context_processors.py` · `catalog/templatetags/` · `reservations/` · `bakery/` · seed · 테스트 도구 · `harness/*.py`
- 함께 영향받는 화면: 상품 상세(`product_detail.html:21`이 `rating_summary`를 쓴다)
- `stock_total`, `ingredient_names`는 목록 템플릿에서만 쓴다. 상세의 재고 · 재료는 `shop_views.py:24-25`가 따로 읽는다.
- 홈의 종류별 상품 수는 `category_nav()`를 쓰는데, 이 함수는 바꾸지 않는다.

## 5. 지킬 기능 후보

- R1~R7
- 종류를 고르면 그 종류만 보인다
- 제목 옆 상품 수 「N개」와 종류 칸의 상품 수
- 리뷰가 없으면 「리뷰 없음」이 흐린 글자로 보인다
- 상품 상세의 리뷰 제목 옆 평균 별점
- 골드 회원이면 목록의 회원가 칸이 지금과 같게 보인다(금액이 맞는지는 문제 2에서 다룬다)

## 6. 남는 한계

- 쿼리 수는 상품 수와 무관해지지만, 600행을 그리는 시간은 여전히 행 수에 비례한다. 요청서의 「시간이 함께 늘지 않는다」는 제약 1(페이지를 나누지 않는다) 아래에서는 글자 그대로 만족할 수 없다. 얼마나 빨라지는지는 고친 뒤 측정해야 안다.
- 방법 A의 메모리와 시간 효과는 재지 않았다.
