"""문제 2 회원가 — 재현 테스트. 고치기 전에는 실패가 정상이고, 고친 뒤 통과해야 한다."""

from django.test import TestCase, override_settings

from harness.problems.p2_member_price import describe_follow, follow_report, source_report

from .factories import make_category, make_product
from .pricing_flow import screen_prices


class MemberPriceProblemTests(TestCase):
    def walnut(self):
        return make_product("호두 깜빠뉴", make_category(), price=4350, slug="walnut-campagne").slug

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    # 경우: 골드, 호두 깜빠뉴(4,350원) 2개 → 장바구니 단가 = 상세 회원가, 장바구니 합계 = 주문 금액
    def test_c1_cart_price_matches_detail(self):
        for quantity in [2]:
            with self.subTest(quantity=quantity):
                slug = self.walnut()  # Given
                seen = screen_prices(self.client, slug, quantity=quantity)  # When
                cart = (seen["cart_unit"], seen["cart_total"])  # Then
                expected = (seen["detail"], seen["order_total"])
                self.assertEqual(cart, expected, f"장바구니 {cart} ≠ 상세 회원가 · 주문 금액 {expected}")

    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    # 경우: 할인율 15%로 덮어쓴 골드, 호두 깜빠뉴(4,350원) 2개 → 다섯 화면 모두 따름(「3,690원」 · 「골드 회원 15% 할인」)
    def test_g1_all_screens_follow_rate_setting(self):
        for rate in [15]:
            with self.subTest(rate=rate), override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": rate}):
                slug = self.walnut()  # Given
                report = follow_report(screen_prices(self.client, slug))  # When
                self.assertTrue(all(ok for ok, _ in report.values()), describe_follow(report))  # Then

    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    # 경우: 앱 코드의 설정 참조와 하드코딩 → 설정 참조 1곳, 하드코딩 0곳
    def test_g2_rate_is_read_in_one_place(self):
        for reads, literals in [(1, 0)]:
            with self.subTest(reads=reads, literals=literals):
                found = source_report()  # Given · When
                counts = (len(found["setting_reads"]), len(found["literals"]))  # Then
                self.assertEqual(counts, (reads, literals), f"설정 참조 {counts[0]}곳 · 하드코딩 {counts[1]}곳")
