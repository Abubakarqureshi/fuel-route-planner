import random

from django.test import SimpleTestCase

from planner.services.fuel_optimizer import find_unreachable_gap, plan_purchases

from .factories import build_stop


def exhaustive_minimum(stops, route_miles, range_miles, stop_penalty):
    """Lowest spend plus penalties from trying every whole-mile purchase at every station.

    Assumes one mile per gallon.
    """
    cost_by_fuel = {range_miles: 0}
    position = 0
    for stop in [*stops, None]:
        next_position = stop.route_mile if stop else route_miles
        driven = next_position - position
        position = next_position
        cost_by_fuel = {f - driven: c for f, c in cost_by_fuel.items() if f >= driven}
        if stop is None:
            return min(cost_by_fuel.values(), default=None)
        after_buying = {}
        for fuel, cost in cost_by_fuel.items():
            for level in range(fuel, range_miles + 1):
                bought = level - fuel
                total = cost + bought * stop.price + (stop_penalty if bought else 0)
                after_buying[level] = min(total, after_buying.get(level, float("inf")))
        cost_by_fuel = after_buying


class PlanPurchasesTests(SimpleTestCase):
    def plan(self, stops, route_miles, stop_penalty=0):
        """Plan for 500 miles of range at 10 mpg, returning (mile, gallons) pairs."""
        stops = [build_stop(mile, price) for mile, price in stops]
        purchases = plan_purchases(stops, route_miles, 500, 10, stop_penalty)
        return [(p.stop.route_mile, round(p.gallons, 6)) for p in purchases]

    def test_no_purchase_when_the_first_tank_is_enough(self):
        self.assertEqual(self.plan([(100, 1.0)], route_miles=500), [])
        self.assertEqual(self.plan([], route_miles=300), [])

    def test_buys_only_what_is_needed_to_finish(self):
        self.assertEqual(self.plan([(400, 3.0)], route_miles=600), [(400, 10)])

    def test_buys_just_enough_to_reach_a_cheaper_station(self):
        stops = [(400, 4.0), (600, 2.0)]
        self.assertEqual(self.plan(stops, route_miles=1000), [(400, 10), (600, 40)])

    def test_fills_up_before_dearer_stations(self):
        stops = [(400, 2.0), (800, 4.0)]
        self.assertEqual(self.plan(stops, route_miles=1000), [(400, 40), (800, 10)])

    def test_skips_a_stop_that_saves_nothing(self):
        stops = [(100, 3.0), (200, 3.0), (300, 3.0)]
        self.assertEqual(len(self.plan(stops, route_miles=700, stop_penalty=0.01)), 1)

    def test_penalty_trades_a_small_saving_for_fewer_stops(self):
        # Each station is one cent cheaper than the last, so free stops are always worth making.
        stops = [(400, 3.00), (500, 2.99), (600, 2.98), (700, 2.97)]
        prices = dict(stops)

        def fuel_cost(plan):
            return sum(gallons * prices[mile] for mile, gallons in plan)

        cheapest = self.plan(stops, route_miles=1100, stop_penalty=0)
        self.assertEqual(cheapest, [(500, 10), (600, 10), (700, 40)])
        self.assertAlmostEqual(fuel_cost(cheapest), 178.50)

        # Skipping mile 600 costs 10 cents, which is less than the $1 penalty.
        fewer_stops = self.plan(stops, route_miles=1100, stop_penalty=1)
        self.assertEqual(fewer_stops, [(500, 20), (700, 40)])
        self.assertAlmostEqual(fuel_cost(fewer_stops), 178.60)

    def test_penalty_keeps_a_stop_that_saves_more_than_it(self):
        stops = [(400, 4.0), (600, 2.0)]
        self.assertEqual(self.plan(stops, route_miles=1000, stop_penalty=1), [(400, 10), (600, 40)])

    def test_gap_equal_to_the_range_is_reachable(self):
        self.assertEqual(self.plan([(500, 3.0)], route_miles=1000), [(500, 50)])

    def test_reports_unreachable_gaps(self):
        cases = {
            "before the first station": ([501], 600, (0, 501)),
            "between stations": ([100, 700], 800, (100, 700)),
            "before the destination": ([100], 601, (100, 601)),
            "no stations": ([], 501, (0, 501)),
            "exactly one tank": ([500], 1000, None),
        }
        for name, (miles, route_miles, expected) in cases.items():
            with self.subTest(name):
                stops = [build_stop(mile, 3.0) for mile in miles]
                self.assertEqual(find_unreachable_gap(stops, route_miles, 500), expected)

    def test_matches_exhaustive_search_on_random_trips(self):
        rng = random.Random(42)
        solved = 0
        for case in range(400):
            range_miles, route_miles = rng.randint(5, 15), rng.randint(5, 50)
            # Few distinct prices, so that ties are common.
            stops = [
                build_stop(rng.randint(0, route_miles), rng.randint(1, 6))
                for _ in range(rng.randint(0, 14))
            ]
            stops.sort(key=lambda s: (s.route_mile, s.price))
            penalty = rng.choice([0, 1, 3, 10])
            expected = exhaustive_minimum(stops, route_miles, range_miles, penalty)
            with self.subTest(case=case):
                if expected is None:
                    self.assertIsNotNone(find_unreachable_gap(stops, route_miles, range_miles))
                    continue
                self.assertIsNone(find_unreachable_gap(stops, route_miles, range_miles))
                purchases = plan_purchases(stops, route_miles, range_miles, 1, penalty)
                cost = sum(p.gallons * p.stop.price + penalty for p in purchases)
                self.assertAlmostEqual(cost, expected)
                self._assert_drivable(purchases, route_miles, range_miles)
                solved += 1
        self.assertGreater(solved, 100)

    def _assert_drivable(self, purchases, route_miles, range_miles):
        fuel, position = range_miles, 0
        for purchase in purchases:
            fuel -= purchase.stop.route_mile - position
            position = purchase.stop.route_mile
            self.assertGreaterEqual(fuel, -1e-6)
            fuel += purchase.gallons  # One mile per gallon
            self.assertLessEqual(fuel, range_miles + 1e-6)
        self.assertGreaterEqual(fuel - (route_miles - position), -1e-6)
