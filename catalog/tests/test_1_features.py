"""문제 1 상품 목록 — 지킬 기능(회귀 테스트). 기대값은 업무 규칙(docs/rules-1.md)으로 계산한 값이다."""

import re

from django.test import TestCase

from catalog.models import Review, Stock

from .factories import make_category, make_product, make_store
from .pages import by_name, names, read_rows


class ProductListFeatureTests(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)
        self.main = make_store("본점")
        self.gangnam = make_store("강남점")
        self.suwon = make_store("수원점", is_open=False)

    def html(self, url="/products/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def rows(self, url="/products/"):
        return by_name(read_rows(self.html(url)))

    def detail_rating(self, slug):
        found = re.search(r"<h2>리뷰\s*<span[^>]*>(.*?)</span>", self.html(f"/products/{slug}/"), re.S)
        return " ".join(found.group(1).split())

    def make_rating_products(self):
        """별점 정답 데이터셋: 4·4·5·4점 + 숨김 1점 / 리뷰 0개 / 5점 1개 / 숨김 리뷰만."""
        make_product("평균 롤", self.cake, slug="avg", reviews=[4, 4, 5, 4, (1, True)])
        make_product("새 롤", self.cake, slug="none")
        make_product("하나 롤", self.cake, slug="one", reviews=[5])
        make_product("숨김 롤", self.cake, slug="hidden", reviews=[(2, True)])

    # 기능: 판매 중인 상품만 목록에 보인다 (R1) · F-CATALOG-001 · T-CATALOG-001-FUNC-001
    # 경우: 판매 중 5개 + 판매 중지 1개 → 5줄만 보이고 판매 중지 상품은 없다
    def test_r1_only_active_products_are_listed(self):
        for name in ["가 롤", "나 롤", "다 롤", "라 롤", "마 롤"]:
            make_product(name, self.cake)
        make_product("바 롤", self.cake, is_active=False)

        listed = names(read_rows(self.html()))

        self.assertEqual(listed, ["가 롤", "나 롤", "다 롤", "라 롤", "마 롤"], "판매 중 5개 + 판매 중지 1개 → 5줄")

    # 기능: 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다 (R2) · F-CATALOG-002 · T-CATALOG-002-FUNC-001
    # 경우: 종류 순서 · 이름순과 다르게 등록한 상품 → 종류 순서, 그 안에서 상품명 가나다순
    def test_r2_category_order_then_name(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("우유 식빵", bread)
        make_product("호두 롤", self.cake)
        make_product("건포도 식빵", bread)
        make_product("녹차 롤", self.cake)

        listed = names(read_rows(self.html()))

        self.assertEqual(listed, ["녹차 롤", "호두 롤", "건포도 식빵", "우유 식빵"])

    # 기능: 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다 (R3) · F-CATALOG-003 · T-CATALOG-003-FUNC-001
    # 경우: 이름순과 다르게 넣은 재료 3개(호두 · 버터 · 밀가루) → 「밀가루, 버터, 호두」
    def test_r3_three_ingredients_are_all_shown_in_korean_order(self):
        make_product("가 롤", self.cake, ingredients=["호두", "버터", "밀가루"])

        self.assertEqual(self.rows()["가 롤"]["ingredients"], "밀가루, 버터, 호두")

    # 기능: 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다 (R3) · F-CATALOG-003 · T-CATALOG-003-FUNC-002
    # 경우: 재료 4개(설탕 · 달걀 · 호두 · 버터) → 「달걀, 버터, 설탕 외 1개」
    def test_r3_fourth_ingredient_is_folded_per_product(self):
        make_product("가 롤", self.cake, ingredients=["호두", "버터", "밀가루"])
        make_product("나 롤", self.cake, ingredients=["설탕", "달걀", "호두", "버터"])

        rows = self.rows()

        self.assertEqual(rows["나 롤"]["ingredients"], "달걀, 버터, 설탕 외 1개")
        self.assertEqual(rows["가 롤"]["ingredients"], "밀가루, 버터, 호두")

    # 기능: 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다 (R4) · F-CATALOG-004 · T-CATALOG-004-FUNC-001
    # 경우: 영업 매장 재고 0개 · 기록 없음 · 1개 → 「품절」 · 「품절」 · 「1개」
    def test_r4_sold_out_boundary(self):
        make_product("영 롤", self.cake, stocks=[(self.main, 0)])
        make_product("무 롤", self.cake)
        make_product("일 롤", self.cake, stocks=[(self.main, 1)])

        rows = self.rows()

        self.assertEqual(rows["영 롤"]["stock"], "품절", "영업 매장 재고 0개")
        self.assertEqual(rows["무 롤"]["stock"], "품절", "재고 기록 없음")
        self.assertEqual(rows["일 롤"]["stock"], "1개", "영업 매장 재고 1개")

    # 기능: 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다 (R4) · F-CATALOG-004 · T-CATALOG-004-FUNC-002
    # 경우: 영업 3개 · 4개 + 휴업 10개, 휴업에만 5개 → 「7개」, 「품절」
    def test_r4_only_open_stores_are_summed(self):
        make_product(
            "합 롤", self.cake, reviews=[5, 4, 3],
            stocks=[(self.main, 3), (self.gangnam, 4), (self.suwon, 10)],
        )
        make_product("휴 롤", self.cake, stocks=[(self.suwon, 5)])

        rows = self.rows()

        self.assertEqual(rows["합 롤"]["stock"], "7개", "영업 3개 + 4개, 휴업 10개 제외")
        self.assertEqual(rows["휴 롤"]["stock"], "품절", "휴업 매장에만 5개")

    # 기능: 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다 (R5) · F-CATALOG-005 · T-CATALOG-005-FUNC-001
    # 경우: 4 · 4 · 5 · 4점 + 숨김 1점, 리뷰 0개, 5점 1개, 숨김만 → 「4.3 (4)」, 「리뷰 없음」, 「5.0 (1)」, 「리뷰 없음」
    def test_r5_rating_excludes_hidden_and_rounds_half_up(self):
        self.make_rating_products()

        rows = self.rows()

        self.assertEqual(rows["평균 롤"]["rating"], "4.3 (4)", "17점 ÷ 4개 = 4.25")
        self.assertEqual(rows["새 롤"]["rating"], "리뷰 없음")
        self.assertEqual(rows["하나 롤"]["rating"], "5.0 (1)")
        self.assertEqual(rows["숨김 롤"]["rating"], "리뷰 없음", "보이는 리뷰 0개")

    # 기능: 상품명을 누르면 그 상품의 상세 화면으로 간다 (R6) · F-CATALOG-006 · T-CATALOG-006-FUNC-001
    # 경우: slug가 cake-001 · cake-002인 상품의 이름 링크 → 각 상품의 상세 화면
    def test_r6_name_links_to_its_own_detail(self):
        make_product("가 롤", self.cake, slug="cake-001")
        make_product("나 롤", self.cake, slug="cake-002")

        rows = self.rows()

        for name, slug in [("가 롤", "cake-001"), ("나 롤", "cake-002")]:
            self.assertEqual(rows[name]["href"], f"/products/{slug}/")
            self.assertIn(f'<h1 id="product-name">{name}</h1>', self.html(rows[name]["href"]))

    # 기능: 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다 (R7) · F-CATALOG-007 · T-CATALOG-007-FUNC-001
    # 경우: 3+4개 · 4점에서 본점 8개 · 5점 추가, 이어서 5점 숨김 → 「7개」「4.0 (1)」, 「12개」「4.5 (2)」, 「4.0 (1)」
    def test_r7_changes_show_on_next_request(self):
        product = make_product("가 롤", self.cake, reviews=[4], stocks=[(self.main, 3), (self.gangnam, 4)])
        before = self.rows()["가 롤"]
        self.assertEqual((before["stock"], before["rating"]), ("7개", "4.0 (1)"))

        Stock.objects.filter(product=product, store=self.main).update(quantity=8)
        added = Review.objects.create(product=product, rating=5)
        after = self.rows()["가 롤"]
        self.assertEqual((after["stock"], after["rating"]), ("12개", "4.5 (2)"), "본점 3→8개, 5점 리뷰 추가")

        added.is_hidden = True
        added.save()
        self.assertEqual(self.rows()["가 롤"]["rating"], "4.0 (1)", "5점 리뷰 숨김")

    # 기능: 상품 상세의 별점도 목록과 같게 보인다 (R8) · F-CATALOG-008 · T-CATALOG-008-FUNC-001
    # 경우: 별점 4가지 상품의 상세와 목록 → 둘 다 「4.3 (4)」, 「리뷰 없음」, 「5.0 (1)」, 「리뷰 없음」
    def test_r8_detail_rating_matches_list(self):
        self.make_rating_products()

        rows = self.rows()

        for name, slug, rating in [
            ("평균 롤", "avg", "4.3 (4)"),
            ("새 롤", "none", "리뷰 없음"),
            ("하나 롤", "one", "5.0 (1)"),
            ("숨김 롤", "hidden", "리뷰 없음"),
        ]:
            self.assertEqual(self.detail_rating(slug), rating, f"{name} 상세 별점")
            self.assertEqual(rows[name]["rating"], rating, f"{name} 목록 별점")

    # 기능: 종류를 고르면 그 종류만 보이고, 줄마다 종류 이름이 보인다 (R9) · F-CATALOG-009 · T-CATALOG-009-FUNC-001
    # 경우: 케이크 1개 + 식빵 1개, 전체와 식빵 선택 → 줄마다 종류 이름, 식빵 선택은 식빵 1줄
    def test_r9_category_filter_and_category_cell(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("호두 롤", self.cake)
        make_product("우유 식빵", bread)

        everything = self.rows()
        only_bread = self.rows("/products/?category=bread")

        self.assertEqual({n: r["category"] for n, r in everything.items()}, {"호두 롤": "케이크", "우유 식빵": "식빵"})
        self.assertEqual(list(only_bread), ["우유 식빵"])

    # 기능: 제목 옆 상품 수와 종류 칸의 상품 수는 판매 중인 상품만 센다 (R10) · F-CATALOG-010 · T-CATALOG-010-FUNC-001
    # 경우: 케이크 2개 + 판매 중지 1개, 식빵 1개 → 「3개」(케이크 선택 「2개」), 「케이크 (2)」 「식빵 (1)」
    def test_r10_counts_show_active_products(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("가 롤", self.cake)
        make_product("나 롤", self.cake)
        make_product("다 롤", self.cake, is_active=False)
        make_product("우유 식빵", bread)

        everything = self.html()
        only_cake = self.html("/products/?category=cake")

        self.assertIn('id="row-count">3개<', everything)
        self.assertIn('id="row-count">2개<', only_cake)
        for page in (everything, only_cake):
            self.assertIn("케이크 (2)", page)
            self.assertIn("식빵 (1)", page)

    # 기능: 골드 회원이면 회원가 칸이 보이고, 일반 회원이면 칸이 없다 (R11) · F-PRICING-008 · T-PRICING-008-FUNC-001
    # 경우: 정가 4,000원 · 5,500원을 일반 · 골드로 → 일반은 칸 없음, 골드는 「3,600원」 「4,950원」
    def test_r11_gold_member_price_column(self):
        make_product("가 롤", self.cake, price=4000)
        make_product("나 롤", self.cake, price=5500)
        self.assertNotIn("member_price", self.rows()["가 롤"])

        self.client.post("/member/tier/", {"tier": "gold", "next": "/"})
        rows = self.rows()

        self.assertEqual(rows["가 롤"]["member_price"], "3,600원", "4,000원 × 90%")
        self.assertEqual(rows["나 롤"]["member_price"], "4,950원", "5,500원 × 90%")

    # 기능: 「리뷰 없음」은 흐린 글자로 보이고, 별점이 있으면 흐리지 않다 (R12) · F-CATALOG-011 · T-CATALOG-011-FUNC-001
    # 경우: 5점 1개 상품 + 리뷰 없는 상품 → 「5.0 (1)」은 흐림 없음, 「리뷰 없음」은 흐림
    def test_r12_no_review_is_muted(self):
        make_product("가 롤", self.cake, reviews=[5])
        make_product("나 롤", self.cake)

        cells = re.findall(r'<td data-col="rating" class="([^"]*)">([^<]*)</td>', self.html())

        self.assertEqual(cells, [("", "5.0 (1)"), ("muted", "리뷰 없음")])
