"""문제 3 픽업 예약 — 지킬 기능(회귀 테스트). 기대값은 업무 규칙(docs/rules-3.md)으로 정한 값이다.

지금 = 2026-12-01(화) 14:00(서울)로 고정한다. 매장은 본점(08:00~20:00, 월요일 휴무), 상품은 호두 깜빠뉴(하루 한도 12개)다.
월요일 · 일요일 픽업은 재현 테스트(C1)의 몫이라 여기서는 쓰지 않는다.
"""

import re
from types import SimpleNamespace

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation

from .flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = r"^예약 완료: 확인 번호 P\d{5}$"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
MSG_INPUT = "입력을 확인해 주세요(매장, 상품, 수량, 날짜, 시각)."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


class PickupFeatureTests(TestCase):
    def setUp(self):
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self.walnut = make_product("호두 깜빠뉴", make_category(), slug="walnut-campagne")
        DailyCapacity.objects.create(store=self.store, product=self.walnut, daily_limit=12)

    def prior(self, when, quantity, store=None, product=None):
        """먼저 있던 예약 한 건을 저장한다."""
        Reservation.objects.create(store=store or self.store, product=product or self.walnut, quantity=quantity,
                                   pickup_at=at(when), created_at=at(NOW))

    def book(self, pickup, quantity=2, store=None, slug="walnut-campagne"):
        """지금을 고정하고 화면에 예약을 보낸다. pickup은 "2026-12-02 11:00" 꼴."""
        with frozen_now(NOW):
            return reserve(self.client, store or self.store, slug, quantity, *pickup.split(" "))

    def status_rows(self, html):
        """「예약 현황」 표의 행: (픽업 날짜, 매장, 상품, 예약 합계, 하루 한도, 상태)."""
        rows = []
        for row in re.findall(r"<tr>(.*?)</tr>", html, re.S):
            cells = re.findall(r'data-col="\w+">(.*?)</td>', row, re.S)
            if cells:
                rows.append(tuple(" ".join(re.sub(r"<[^>]+>", "", cell).split()) for cell in cells))
        return rows

    def assert_result(self, when, quantity, expected, store=None, slug="walnut-campagne"):
        """예약을 보내 결과 문구와 늘어난 저장 수를 확인한다. expected가 None이면 접수."""
        before = saved_counts()
        result = self.book(when, quantity, store, slug)
        added = {key: saved_counts()[key] - before[key] for key in before}
        if expected is None:
            self.assertRegex(result["message"], DONE)
            self.assertEqual(added, {"reservations": 1, "notifications": 1})
        else:
            self.assertEqual(result["message"], expected)
            self.assertEqual(added, {"reservations": 0, "notifications": 0})

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    # 경우: 수요일 12-02 11:00, 2개 → 「예약 완료」 · 예약 1건 · 알림 1건
    def test_ok_valid_reservation_is_saved_with_notification(self):
        for when, quantity in [("2026-12-02 11:00", 2)]:
            with self.subTest(when=when):
                Reservation.objects.all().delete()  # Given
                result = self.book(when, quantity)  # When
                self.assertRegex(result["message"], DONE)  # Then
                self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    # 경우: 12-02의 19:30 · 19:31 · 08:00 · 07:59 → 예약 완료 · 「픽업 시각은 08:00~19:30 사이여야 합니다.」 · 예약 완료 · 같은 안내로 거절
    def test_rp2_pickup_within_hours(self):
        for clock, expected in [("19:30", None), ("19:31", MSG_HOURS), ("08:00", None), ("07:59", MSG_HOURS)]:
            with self.subTest(clock=clock):
                Reservation.objects.all().delete()  # Given
                self.assert_result(f"2026-12-02 {clock}", 2, expected)  # When · Then

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    # 경우: 지금이 14:00일 때 16:00 · 15:59 → 예약 완료 · 「픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다.」
    def test_rp3_lead_time(self):
        for clock, expected in [("16:00", None), ("15:59", MSG_LEAD)]:
            with self.subTest(clock=clock):
                Reservation.objects.all().delete()  # Given
                self.assert_result(f"2026-12-01 {clock}", 2, expected)  # When · Then

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    # 경우: 오늘 12-01 16:00 · 지난 11-28 16:00 · 7일째 12-08 11:00 · 8일째 12-09 11:00 → 예약 완료 · 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」 · 예약 완료 · 같은 안내로 거절
    def test_rp4_pickup_within_seven_days(self):
        for when, expected in [("2026-12-01 16:00", None), ("2026-11-28 16:00", MSG_DAYS),
                               ("2026-12-08 11:00", None), ("2026-12-09 11:00", MSG_DAYS)]:
            with self.subTest(when=when):
                Reservation.objects.all().delete()  # Given
                self.assert_result(when, 2, expected)  # When · Then

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    # 경우: 12-02 11:00에 1개 · 0개 · 10개 · 11개 → 예약 완료 · 「한 번에 1~10개까지 예약할 수 있습니다.」 · 예약 완료 · 같은 안내로 거절
    def test_rp5_quantity_between_one_and_ten(self):
        for quantity, expected in [(1, None), (0, MSG_QUANTITY), (10, None), (11, MSG_QUANTITY)]:
            with self.subTest(quantity=quantity):
                Reservation.objects.all().delete()  # Given
                self.assert_result("2026-12-02 11:00", quantity, expected)  # When · Then

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    # 경우: 12-02 12:00에 먼저 있던 예약과 같은 시각으로 10+2 · 10+3 · 12+1 · 한도 행 없는 상품 18+2 · 18+3 · 다른 날 · 다른 상품 · 다른 매장의 10개 뒤 10개 → 예약 완료 · 「남은 수량 2개」 · 「남은 수량 0개」 · 예약 완료 · 「남은 수량 2개」 · 예약 완료 · 예약 완료 · 예약 완료
    def test_rp6_daily_limit_at_same_time(self):
        loaf = make_product("우유 식빵", make_category("식빵"), slug="milk-loaf")
        other_store = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=6)
        same = "2026-12-02 12:00"
        rows = [  # (경우, 먼저 있던 예약, 이번 상품, 이번 수량, 기대 안내)
            ("10+2", {"when": same, "quantity": 10}, "walnut-campagne", 2, None),
            ("10+3", {"when": same, "quantity": 10}, "walnut-campagne", 3, msg_over(2)),
            ("12+1", {"when": same, "quantity": 12}, "walnut-campagne", 1, msg_over(0)),
            ("기본 한도 18+2", {"when": same, "quantity": 18, "product": loaf}, "milk-loaf", 2, None),
            ("기본 한도 18+3", {"when": same, "quantity": 18, "product": loaf}, "milk-loaf", 3, msg_over(2)),
            ("다른 날", {"when": "2026-12-03 12:00", "quantity": 10}, "walnut-campagne", 10, None),
            ("다른 상품", {"when": same, "quantity": 10, "product": loaf}, "walnut-campagne", 10, None),
            ("다른 매장", {"when": same, "quantity": 10, "store": other_store}, "walnut-campagne", 10, None),
        ]
        for case, prior, slug, quantity, expected in rows:
            with self.subTest(case=case):
                Reservation.objects.all().delete()  # Given
                self.prior(**prior)
                self.assert_result(same, quantity, expected, slug=slug)  # When · Then

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    # 경우: 12-09 11개 · 12-09 19:45 · 12-01 07:00 · 12-01 15:00에 한도 초과 · 12-02 19:31에 한도 초과 · 12-02 07:00 11개 → 수량 안내 · 날짜 범위 안내 · 영업시간 안내 · 2시간 안내 · 영업시간 안내 · 수량 안내
    def test_prio_only_the_first_broken_rule_is_shown(self):
        rows = [  # (픽업, 수량, 그 시각에 먼저 있던 수량, 기대 안내)
            ("2026-12-09 11:00", 11, 0, MSG_QUANTITY),
            ("2026-12-09 19:45", 2, 0, MSG_DAYS),
            ("2026-12-01 07:00", 2, 0, MSG_HOURS),
            ("2026-12-01 15:00", 1, 12, MSG_LEAD),
            ("2026-12-02 19:31", 1, 12, MSG_HOURS),
            ("2026-12-02 07:00", 11, 0, MSG_QUANTITY),
        ]
        for when, quantity, already, expected in rows:
            with self.subTest(when=when, quantity=quantity):
                Reservation.objects.all().delete()  # Given
                if already:
                    self.prior(when, already)
                self.assert_result(when, quantity, expected)  # When · Then

    # 기능: 「예약 현황」 표는 픽업 날짜 · 매장 · 상품별 예약 합계와 하루 한도, 상태를 보여 준다 (ST) · F-PICKUP-010 · T-PICKUP-010-FUNC-001
    # 경우: 12-02 11:00 4개 뒤 12:00 3개 예약 · 저장된 6+6개 · 저장된 13개 · 한도 행 없는 상품 1개 · 12-03 08:00 2개 → 「7개 / 12개 정상」 · 「12개 / 12개 정상」 · 「13개 / 12개 한도 초과」 · 「1개 / 20개 정상」 · 「12-03(목) 2개 / 12개 정상」
    def test_st_status_table_sums_by_date_store_product(self):
        loaf = make_product("우유 식빵", make_category("식빵"), slug="milk-loaf")
        store = "본점 (08:00~20:00, 월요일 휴무)"
        wed, thu = "12-02(수)", "12-03(목)"
        rows = [  # (경우, 저장돼 있던 예약 [(일시, 수량, 상품)], 화면에서 더 예약 (일시, 수량) 또는 None, 표의 행)
            ("예약하면 늘어남", [("2026-12-02 11:00", 4, self.walnut)], ("2026-12-02 12:00", 3),
             (wed, store, "호두 깜빠뉴", "7개", "12개", "정상")),
            ("한도까지", [("2026-12-02 11:00", 6, self.walnut), ("2026-12-02 12:00", 6, self.walnut)], None,
             (wed, store, "호두 깜빠뉴", "12개", "12개", "정상")),
            ("한도를 넘음", [("2026-12-02 11:00", 13, self.walnut)], None,
             (wed, store, "호두 깜빠뉴", "13개", "12개", "한도 초과")),
            ("기본 한도", [("2026-12-02 11:00", 1, loaf)], None, (wed, store, "우유 식빵", "1개", "20개", "정상")),
            ("서울 날짜", [("2026-12-03 08:00", 2, self.walnut)], None, (thu, store, "호두 깜빠뉴", "2개", "12개", "정상")),
        ]
        for case, stored, extra, expected in rows:
            with self.subTest(case=case):
                Reservation.objects.all().delete()  # Given
                for when, quantity, item in stored:
                    self.prior(when, quantity, product=item)
                if extra:
                    self.book(*extra)
                with frozen_now(NOW):
                    html = self.client.get("/reservations/new/").content.decode("utf-8")  # When
                self.assertEqual(self.status_rows(html), [expected])  # Then

    # 기능: 입력을 해석할 수 없으면 「입력을 확인해 주세요」를 보이고 저장하지 않는다 (IN) · F-PICKUP-011 · T-PICKUP-011-FUNC-001
    # 경우: 수량 「두개」 · 날짜 빈 칸 · 시각 「25:00」 · 없는 상품 · 없는 매장 · 화면을 처음 열기 → 「입력을 확인해 주세요(매장, 상품, 수량, 날짜, 시각).」 · 저장 0건, 처음 연 화면은 날짜 2026-12-02 · 시각 11:00 · 수량 1
    def test_in_unreadable_input_is_not_saved(self):
        good = {"store": self.store, "slug": "walnut-campagne", "quantity": 2, "date": "2026-12-02", "clock": "11:00"}
        rows = [("수량", {"quantity": "두개"}), ("날짜", {"date": ""}), ("시각", {"clock": "25:00"}),
                ("상품", {"slug": "no-such-bread"}), ("매장", {"store": SimpleNamespace(pk=999999)})]
        for case, wrong in rows:
            with self.subTest(case=case):
                sent = {**good, **wrong}  # Given
                with frozen_now(NOW):
                    result = reserve(self.client, sent["store"], sent["slug"], sent["quantity"], sent["date"], sent["clock"])  # When
                self.assertEqual(result["message"], MSG_INPUT)  # Then
                self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0})
        with self.subTest(case="처음 열기"):
            with frozen_now(NOW):  # Given
                html = self.client.get("/reservations/new/").content.decode("utf-8")  # When
            values = {name: re.search(rf'name="{name}"[^>]*value="([^"]*)"', html).group(1)
                      for name in ("pickup_date", "pickup_time", "quantity")}
            self.assertEqual(values, {"pickup_date": "2026-12-02", "pickup_time": "11:00", "quantity": "1"})  # Then
