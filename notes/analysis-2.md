# 문제 2 골드 회원 금액이 화면마다 다르다 — 원인 분석

코드는 고치지 않았다. 근거는 코드(파일:줄)와 `harness/CONTRACT-2.md` 「재현」 표, `harness/results/2/measure-repro.json`이다.

## 1. 요청이 지나가는 길

1. 목록: `/products/` → `views.product_list` → `product_list.html:22` → `member_price` 필터 (`catalog/templatetags/member.py:14-18`)
2. 상세: `/products/<slug>/` → `shop_views.product_detail` (`shop_views.py:14-28`) → `product_detail.html:9`
3. 장바구니: `/cart/` → `shop_views.cart_view` (`shop_views.py:59-75`) → `cart.html:13-20`
4. 주문: `/order/` → `shop_views.order_create` (`shop_views.py:79-101`, 저장) → `/order/<번호>/` → `order_complete` → `order_complete.html:12-19`
5. 배너: 모든 화면 → `base.html:57` → `header_extra.html:11`

## 2. 원인

회원가를 네 곳에서 따로 계산하고, 배너는 숫자를 글자로 적었다.

| 화면 | 코드 | 할인율 | 끝자리 | 4,350원의 결과 |
|---|---|---|---|---|
| 목록 | `member.py:16-18` | 설정 | 버림 | 3,915 → 3,910 |
| 상세 | `shop_views.py:17-19` | 설정 | 버림 | 3,915 → 3,910 |
| 장바구니 | `shop_views.py:70` | `0.9` 직접 | 10원 단위 반올림 | 3,915 → 3,920, 2개 7,840 |
| 주문 | `shop_views.py:92` | `0.9` 직접 | 버림 | 3,910, 2개 7,820 |
| 배너 | `header_extra.html:11` | 「10%」 글자 | - | 「골드 회원 10% 할인」 |

### 계산한 값과 잰 값

| 화면 | 계산 | 잰 값 |
|---|---|---|
| 목록 · 상세 | 3,910원 | 3,910원 |
| 장바구니 단가 / 합계 | 3,920 / 7,840원 | 3,920 / 7,840원 |
| 주문 금액 | 7,820원 | 7,820원 |
| 15%에서 따라오는 화면 | 목록 · 상세 2곳 | 2/5 |

장바구니가 규칙과 어긋나는 것은 정가 × 0.9의 일의 자리가 5 이상일 때다. 2,990원(2,691)은 모든 계산이 2,690원이다.

### 15%로 바꿀 때 고칠 곳

설정(`bakery/settings.py:69`) 외에 3곳: `shop_views.py:70` · `shop_views.py:92` · `header_extra.html:11`. 설정까지 4곳이고 harness 측정(4곳)과 같다. harness는 1 + 따라오지 않는 화면 수로 세고, 여기서는 코드 줄로 셌다. `shop_views.py:69` 주석은 동작에 영향이 없어 세지 않았다.

## 3. 고치는 방법 두 가지

| | 방법 A: 새 `catalog/pricing.py` | 방법 B: 기존 `templatetags/member.py`를 한 곳으로 |
|---|---|---|
| 바꾸는 곳 | 계산 모듈을 새로 만들고 필터 · 뷰 · 컨텍스트 프로세서 · 배너가 사용 | `discount_rate` 추가, `member_price`가 사용. 뷰 3곳은 `member_price` 호출, 배너는 필터 사용 |
| 바꾸는 파일 | `pricing.py` · `member.py` · `shop_views.py` · `context_processors.py` · `header_extra.html` (5개) | `member.py` · `shop_views.py` · `header_extra.html` (3개) |
| 화면 값 위험 | 장바구니만 3,920 → 3,910 (규칙대로) | 같다 |
| 장점 | 계산이 화면 계층 밖에 있다 | 파일이 적고 이미 규칙대로인 함수를 다시 쓴다 |
| 단점 | 파일이 많고 모든 화면이 실행하는 컨텍스트 프로세서를 바꾼다 | 뷰가 templatetags 모듈을 가져다 쓰고, 버림 규칙이 템플릿 필터 파일에 남는다 |

**추천: 방법 B.** 바꾸는 파일이 적다.

지킬 점

- 설정을 읽는 곳은 `discount_rate` 한 곳뿐이어야 한다. docstring에 `settings.MEMBER_DISCOUNT_RATES`를 적으면 측정이 참조로 센다.
- `product_detail`의 지역 변수 `member_price`(`shop_views.py:19`)가 가져온 함수 이름을 가리지 않게 한다.
- `header_extra.html`에는 `{% load member %}`가 필요하다.
- 금액 표시 형식과 화면 구성은 그대로 둔다(제약 4). 설정값은 바꾸지 않는다(제약 3).

## 4. 범위

- 수정 파일: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html`
- 건드리지 않을 파일: `bakery/settings.py` · `catalog/views.py` · `catalog/models.py` · `catalog/context_processors.py` · `catalog/templatetags/bakery_format.py` · `templates/catalog/` · `templates/base.html` · `reservations/` · seed · 테스트 도구 · `harness/*.py`
- 함께 영향받는 화면: 목록의 회원가 칸, 상품 상세, 주문 완료, 머리글을 쓰는 모든 화면(홈 · 예약 포함)

## 5. 지킬 기능 후보

- P1 ~ P4
- 주문하면 주문이 저장되고 장바구니가 비워진다
- 머리글의 회원 등급 선택
- 상품 상세의 재료 · 영업 매장 재고 · 리뷰 표시
- 기존 매핑 기능: 골드 회원가 칸(F-PRICING-008), 상세 링크(F-CATALOG-006), 상세 별점(F-CATALOG-008), 화면 열림(F-COMMON-001)

## 6. 남는 한계

- 고친 뒤의 설정 참조 1곳 · 하드코딩 0곳 · 5/5는 계산이며 재지 않았다.
- 이미 저장된 주문의 금액은 저장 값 그대로 보인다.
