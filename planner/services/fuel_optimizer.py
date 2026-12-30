"""Chooses where to buy fuel, and how much, to minimize spend plus a penalty for each stop."""

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

from .stations import RouteStation

# Absorbs floating-point error when comparing distances.
EPSILON_MILES = 1e-6

ARRIVED_EMPTY = -1


@dataclass(frozen=True)
class FuelPurchase:
    """Fuel to buy at one stop."""

    stop: RouteStation
    gallons: float


class _Choices(NamedTuple):
    """How each cost in `plan_purchases` was reached, as arrays indexed by position.

    A "source" is where the tank was last filled before the purchase, or ARRIVED_EMPTY.
    """

    full_source: np.ndarray
    empty_source: np.ndarray
    empty_bought_at: np.ndarray


def find_unreachable_gap(stops, route_miles, range_miles):
    """Return the first (start_mile, end_mile) too long for one tank, or None.

    `stops` must be in driving order.
    """
    previous = 0.0
    for position in [*(stop.route_mile for stop in stops), route_miles]:
        if position - previous > range_miles + EPSILON_MILES:
            return previous, position
        previous = position
    return None


def plan_purchases(stops, route_miles, range_miles, miles_per_gallon, stop_penalty):
    """Return the best purchases, in driving order, for a vehicle that starts with a full tank.

    "Best" means the lowest fuel spend plus `stop_penalty` dollars per stop. `stops` must be in
    driving order with no unreachable gap.

    In a best plan, every stop either fills the tank or buys just enough to arrive at the next
    stop empty. Anything in between could be shifted towards the cheaper of the two stations. So
    it is enough to track two costs per station, and work forwards along the route:

    * `full_cost[i]`: cheapest way to leave station i with a full tank.
    * `empty_cost[i]`: cheapest way to arrive at station i with an empty tank.
    """
    # Index 0 is the start of the route and the last index is the destination.
    positions = np.array([0.0, *(stop.route_mile for stop in stops), route_miles])
    destination = len(positions) - 1

    full_cost = np.full(len(positions), np.inf)
    empty_cost = np.full(len(positions), np.inf)
    full_cost[0] = 0.0
    # How each cost was reached. See _Choices.
    full_source = np.full(len(positions), ARRIVED_EMPTY)
    empty_source = np.full(len(positions), ARRIVED_EMPTY)
    empty_bought_at = np.zeros(len(positions), dtype=int)

    for i, stop in enumerate(stops, start=1):
        cost_per_mile = stop.price / miles_per_gallon
        first = np.searchsorted(positions, positions[i] - range_miles - EPSILON_MILES)

        # Cost of filling up here for each way of arriving, then the best of the first n ways.
        fill_costs = stop_penalty + np.concatenate(
            (
                [empty_cost[i] + cost_per_mile * range_miles],
                full_cost[first:i] + cost_per_mile * (positions[i] - positions[first:i]),
            )
        )
        sources = np.concatenate(([ARRIVED_EMPTY], np.arange(first, i)))
        best_costs = np.minimum.accumulate(fill_costs)
        ways = np.arange(len(fill_costs))
        best_ways = np.maximum.accumulate(np.where(fill_costs == best_costs, ways, 0))

        full_cost[i] = best_costs[-1]
        full_source[i] = sources[best_ways[-1]]

        # Buying just enough to reach a later stop costs the same as filling up, less the fuel
        # not needed. It only applies to sources too far away to have reached that stop already.
        # Those are the earliest ones, which is why a running minimum is enough.
        end = np.searchsorted(positions, positions[i] + range_miles + EPSILON_MILES, side="right")
        later = np.arange(i + 1, end)
        usable = np.searchsorted(positions[first:i], positions[later] - range_miles, side="right")
        unused_miles = range_miles - (positions[later] - positions[i])
        costs = best_costs[usable] - cost_per_mile * unused_miles

        improved = costs < empty_cost[later]
        empty_cost[later[improved]] = costs[improved]
        empty_source[later[improved]] = sources[best_ways[usable[improved]]]
        empty_bought_at[later[improved]] = i

    # Finish either empty, or on what is left from the last fill-up.
    first = np.searchsorted(positions, route_miles - range_miles - EPSILON_MILES)
    last_fill = first + int(np.argmin(full_cost[first:destination]))
    index, is_empty = last_fill, False
    if empty_cost[destination] < full_cost[last_fill]:
        index, is_empty = destination, True

    choices = _Choices(full_source, empty_source, empty_bought_at)
    return _trace_purchases(
        stops, positions, choices, index, is_empty, range_miles, miles_per_gallon
    )


def _trace_purchases(stops, positions, choices, index, is_empty, range_miles, miles_per_gallon):
    """Follow the recorded choices back from the end of the route to list the purchases."""
    purchases = []
    while index != 0:
        if is_empty:
            station, source = choices.empty_bought_at[index], choices.empty_source[index]
            miles_on_leaving = positions[index] - positions[station]
        else:
            station, source = index, choices.full_source[index]
            miles_on_leaving = range_miles

        is_empty = source == ARRIVED_EMPTY
        miles_on_arrival = (
            0.0 if is_empty else range_miles - (positions[station] - positions[source])
        )
        miles_bought = float(miles_on_leaving - miles_on_arrival)
        if miles_bought > EPSILON_MILES:
            purchases.append(FuelPurchase(stops[station - 1], miles_bought / miles_per_gallon))
        index = station if is_empty else source
    return purchases[::-1]
