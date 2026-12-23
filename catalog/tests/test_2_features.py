"""문제 2 회원가 — 지킬 기능(회귀 테스트). 기대값은 업무 규칙(docs/rules-2.md)으로 계산한 값이다.

지금 장바구니는 골드 금액이 규칙과 다르므로 여기서는 골드 금액을 장바구니에서 확인하지 않는다(재현 C1이 맡는다).
"""

import re

from django.test import TestCase

from catalog.models import Order, OrderLine

from .factories import make_category, make_product, make_store
from .pricing_flow import _rows, _text, screen_prices, set_tier


class MemberPriceFeatureTests(TestCase):
    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    # 경우: 일반 정가 4,350원 · 같은 상품 골드 · 일반 정가 2,995원 3개 → 「4,350원」 · 「3,910원」 · 「2,995원」 「8,985원」 배너 없음
    def test_p1_basic_tier_sees_list_price(self):
        slug = make_product("가 빵", make_category(), price=4350).slug
        other = make_product("나 빵", make_category(), price=2995).slug
        unit = ("list", "detail", "cart_unit", "order_unit")
        rows = [
            ("일반 4,350원", slug, "basic", 2, {**dict.fromkeys(unit, "4,350원"), "banner": ""}),
            ("골드 4,350원", slug, "gold", 2, dict.fromkeys(("list", "detail", "order_unit"), "3,910원")),
            ("일반 2,995원 3개", other, "basic", 3, {
                **dict.fromkeys(unit, "2,995원"),
                **dict.fromkeys(("cart_line", "cart_total", "order_total"), "8,985원"),
                "banner": "",
            }),
        ]
        for label, target, tier, quantity, expected in rows:
            with self.subTest(label):
                seen = screen_prices(self.client, target, quantity=quantity, tier=tier)  # Given · When
                self.assertEqual({key: seen[key] for key in expected}, expected)  # Then

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    # 경우: 정가 4,350원 · 5,000원의 골드 회원가 → 「3,910원」 · 「4,500원」
    def test_p2_gold_price_is_floored(self):
        for price, expected in [(4350, "3,910원"), (5000, "4,500원")]:
            with self.subTest(price=price):
                slug = make_product(f"빵 {price}", make_category(), price=price).slug  # Given
                seen = screen_prices(self.client, slug)  # When
                self.assertEqual([seen["list"], seen["detail"], seen["order_unit"]], [expected] * 3)  # Then

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    # 경우: 골드 주문 3,910원 2개 · 3,910원 2개 + 4,500원 1개 · 일반 장바구니 4,350원 2개 + 5,000원 1개 → 「7,820원」 · 「12,320원」 · 「13,700원」
    def test_p3_line_and_total_amounts(self):
        rows = [
            ("골드 한 줄", "gold", [(4350, 2)], True, ["7,820원"], "7,820원"),
            ("골드 두 줄", "gold", [(4350, 2), (5000, 1)], True, ["7,820원", "4,500원"], "12,320원"),
            ("일반 장바구니", "basic", [(4350, 2), (5000, 1)], False, ["8,700원", "5,000원"], "13,700원"),
        ]
        for label, tier, items, ordered, lines, total in rows:
            with self.subTest(label):
                set_tier(self.client, tier)  # Given
                self.client.post("/cart/clear/")
                for price, quantity in items:
                    slug = make_product(f"빵 {price}", make_category(), price=price).slug
                    self.client.post(f"/cart/add/{slug}/", {"quantity": quantity})
                response = self.client.post("/order/", follow=True) if ordered else self.client.get("/cart/")  # When
                page = response.content.decode("utf-8")
                seen = [row["line_total"] for row in _rows(page, "data-line")]  # Then
                self.assertEqual((seen, _text(page, "order-total" if ordered else "cart-total")), (lines, total))

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    # 경우: 할인율 10%인 골드 등급 → 「골드 회원 10% 할인」
    def test_p4_banner_shows_applied_rate(self):
        for rate_label, expected in [("10%", "골드 회원 10% 할인")]:
            with self.subTest(rate_label):
                slug = make_product("가 빵", make_category(), price=4350).slug  # Given
                seen = screen_prices(self.client, slug)  # When
                home = self.client.get("/").content.decode("utf-8")
                self.assertEqual([seen["banner"], _text(home, "member-banner")], [expected] * 2)  # Then

    # 기능: 주문하면 주문이 저장되고 장바구니가 비워진다 (P5) · F-PRICING-009 · T-PRICING-009-FUNC-001
    # 경우: 골드 4,350원 2개 주문 · 빈 장바구니에서 주문 → 주문 1건 7,820원 저장 후 장바구니 비움 · 주문 0건
    def test_p5_order_is_saved_and_cart_emptied(self):
        slug = make_product("가 빵", make_category(), price=4350).slug
        for label, quantity, saved in [("2개 주문", 2, [(1, 7820)]), ("빈 장바구니", 0, [])]:
            with self.subTest(label):
                Order.objects.all().delete()  # Given
                set_tier(self.client, "gold")
                self.client.post("/cart/clear/")
                if quantity:
                    self.client.post(f"/cart/add/{slug}/", {"quantity": quantity})
                self.client.post("/order/")  # When
                cart = self.client.get("/cart/").content.decode("utf-8")
                stored = [(order.lines.count(), order.total) for order in Order.objects.all()]  # Then
                self.assertEqual((stored, OrderLine.objects.count()), (saved, len(saved)))
                self.assertIn("장바구니가 비어 있습니다.", cart)

    # 기능: 머리글에서 고른 회원 등급이 다음 화면에도 적용된다 (P6) · F-PRICING-010 · T-PRICING-010-FUNC-001
    # 경우: 머리글에서 골드 선택 · 이어서 일반 선택 → 「골드 회원」 배너 있음 · 「일반 회원」 배너 없음
    def test_p6_selected_tier_stays_on_next_screen(self):
        for tier, label, banner in [("gold", "골드", True), ("basic", "일반", False)]:
            with self.subTest(tier):
                set_tier(self.client, tier)  # Given
                page = self.client.get("/cart/").content.decode("utf-8")  # When
                self.assertIn(f"({label} 회원)", page)  # Then
                self.assertIn(f'<option value="{tier}" selected>{label}</option>', page)
                self.assertEqual('id="member-banner"' in page, banner)

    # 기능: 상품 상세에 재료 · 영업 매장 재고 · 리뷰가 보인다 (P7) · F-PRICING-011 · T-PRICING-011-FUNC-001
    # 경우: 재료 2개 · 영업 3개 + 휴업 10개 · 5점 + 숨김 1점 · 아무것도 없는 상품 → 「밀가루, 호두」 「본점: 3개」 「★5」 「5.0 (1)」 · 「등록된 재료 없음」 「품절」 「리뷰 없음」
    def test_p7_detail_shows_ingredients_stock_reviews(self):
        full = make_product(
            "가 빵", make_category(), ingredients=["호두", "밀가루"], reviews=[5, (1, True)],
            stocks=[(make_store("본점"), 3), (make_store("수원점", is_open=False), 10)],
        ).slug
        empty = make_product("나 빵", make_category()).slug
        rows = [
            ("모두 있음", full, ["재료: 밀가루, 호두", "본점: 3개", "★5", "리뷰 5.0 (1)"], ["수원점", "★1"]),
            ("모두 없음", empty, ["재료: 등록된 재료 없음", "재고 품절", "리뷰 리뷰 없음"], ["★"]),
        ]
        for label, slug, shown, hidden in rows:
            with self.subTest(label):
                page = self.client.get(f"/products/{slug}/").content.decode("utf-8")  # Given · When
                main = re.search(r"<main>(.*?)</main>", page, flags=re.S).group(1)
                text = " ".join(re.sub(r"<[^>]+>", " ", main).split())  # Then
                self.assertEqual([word for word in shown if word not in text], [], text)
                self.assertEqual([word for word in hidden if word in text], [], text)
