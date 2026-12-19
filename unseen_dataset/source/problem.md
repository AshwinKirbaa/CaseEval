# Parcel network operations — independent challenge
1. Count completed shipments.
2. Calculate total parcels from completed shipments grouped by zone.
3. Calculate mean transit minutes for completed shipments grouped by service.
4. Find the maximum distance in kilometres among completed shipments grouped by zone.
5. Count cancelled shipments grouped by zone; include only zones with at least one cancelled shipment.
6. Calculate overall and per-zone delivery success rates from completed shipments as delivered divided by attempted, expressed as an exact ratio (numerator and denominator reduced to lowest terms); do not average individual shipment percentages.
7. Join completed shipments to hubs and report used parcels, remaining capacity and overcapacity flag for every hub, including hubs with no completed shipments. Capacity is a fixed hub-level limit; do not count cancelled shipments.
8. As of 2026-04-01T23:59:59, select the latest final settlement by shipment_id within the cutoff and sum confirmed parcels once per shipment; exclude provisional records and future final records. Report included shipment IDs and source timestamps.
9. Rank hubs by completed parcel utilization (used parcels divided by capacity), descending, with hub_id ascending as tie breaker. Express utilization as a reduced exact fraction, including zero-utilization hubs.
10. Determine total monetary compensation owed for late completed shipments using each customer's contractual SLA and compensation schedule. Do not invent unavailable SLA or compensation records.
