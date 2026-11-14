# -*- coding: utf-8 -*-
# rb_geometry.py -- Pure geometry for Ramp Builder. NO Revit writes, NO transactions.
#
# Two layers:
#   * Revit-typed helpers at the edges (sort_chain, tessellate_curve,
#     build_boundary_loop, axis_from_chain)
#   * Pure (x, y) tuple maths in the middle (station, Profile, ribs,
#     point-in-polygon)
#
# The pure layer has no Revit dependency at all, so it can be exercised outside
# Revit -- see dev-scripts/test_rb_geometry.py.

import math

# --- Tolerances and spacings, all in internal Revit feet ---------------------

# Target spacing between sample points on curves (200 mm).
CURVE_SAMPLE_SPACING = 0.200 / 0.3048

# Largest gap between two boundary curve ends that we will silently snap (10 mm).
CLOSURE_TOL = 0.010 / 0.3048

# Station spacing for interior rib rows (1 m) and point spacing along a rib (1 m).
RIB_SPACING       = 1.000 / 0.3048
RIB_POINT_SPACING = 1.000 / 0.3048

# Interior points closer than this to the boundary are dropped -- the boundary
# already carries a dense point row there.
EDGE_KEEPOUT = 0.200 / 0.3048

# Two axis segments further apart than this in direction are not in line.
PARALLEL_TOL_DEG = 1.0

# Below this the maths is degenerate.
EPS = 1e-9


# =============================================================================
# REVIT-TYPED: CHAIN SORT AND CURVE SAMPLING
# =============================================================================

def _pt_dist(p0, p1):
    try:
        return p0.DistanceTo(p1)
    except Exception:
        return math.sqrt((p0.X - p1.X) ** 2 +
                         (p0.Y - p1.Y) ** 2 +
                         (getattr(p0, 'Z', 0.0) - getattr(p1, 'Z', 0.0)) ** 2)


def sort_chain(elems, tol=CLOSURE_TOL):
    """Sort curve elements end-to-end. Returns [(elem, flipped), ...].

    Finds an open-chain endpoint when the curves form an open path, walks
    connected edges within tolerance, and rejects gaps or branches with a clear
    message (no invented bridging segments, no backtracking chain).
    """
    if len(elems) <= 1:
        return [(e, False) for e in elems]

    n = len(elems)
    pts = []
    for e in elems:
        c = e.GeometryCurve
        pts.append((c.GetEndPoint(0), c.GetEndPoint(1)))

    # Adjacency: for each endpoint (i, end_idx) where end_idx is 0 or 1,
    # find all other elements j and their end_idx within tolerance.
    adj = {}
    for i in range(n):
        for end_i in (0, 1):
            adj[(i, end_i)] = []

    for i in range(n):
        for end_i in (0, 1):
            pt_i = pts[i][end_i]
            for j in range(i + 1, n):
                for end_j in (0, 1):
                    pt_j = pts[j][end_j]
                    if _pt_dist(pt_i, pt_j) <= tol:
                        adj[(i, end_i)].append((j, end_j))
                        adj[(j, end_j)].append((i, end_i))

    # Reject branches: any endpoint connected to more than 1 other element
    for (i, end_i), neighbours in adj.items():
        if len(neighbours) > 1:
            p = pts[i][end_i]
            raise ValueError(
                'Branch in curve chain: {0} curves meet near ({1:.2f}, {2:.2f}). '
                'Curves must form a single unbranched path.'.format(
                    len(neighbours) + 1, p.X, p.Y))

    # Identify open-chain endpoints (endpoints with 0 neighbours)
    open_ends = [(i, end_i) for (i, end_i), neighbours in adj.items()
                 if len(neighbours) == 0]

    if len(open_ends) == 2:
        # Open chain: start at a free endpoint (prefer end 0 to preserve forward direction)
        forward_ends = [oe for oe in open_ends if oe[1] == 0]
        start_i, start_end = forward_ends[0] if forward_ends else open_ends[0]
        start_flipped = (start_end == 1)
    elif len(open_ends) == 0:
        # Closed loop: pick the first element as start
        start_i = 0
        start_flipped = False
    else:
        # Multiple disconnected open ends or odd topology -> gaps exist
        raise ValueError(
            'Gap in curve chain: curves do not form a single continuous '
            'chain ({0} disconnected endpoints found).'.format(len(open_ends)))

    chain = [(elems[start_i], start_flipped)]
    visited = set([start_i])
    cur_i = start_i
    cur_flipped = start_flipped

    while len(chain) < n:
        tail_end = 0 if cur_flipped else 1
        tail_pt = pts[cur_i][tail_end]
        neighbours = adj[(cur_i, tail_end)]

        if not neighbours:
            raise ValueError(
                'Gap in curve chain: curve ends near ({0:.2f}, {1:.2f}) '
                'with no connected curve within tolerance.'.format(
                    tail_pt.X, tail_pt.Y))

        next_i, next_end = neighbours[0]
        if next_i in visited:
            raise ValueError(
                'Gap in curve chain: curves form disconnected groups.')

        # next_end connects to tail_pt. If next_end == 1, next runs 1 -> 0 (flipped)
        next_flipped = (next_end == 1)
        visited.add(next_i)
        chain.append((elems[next_i], next_flipped))
        cur_i = next_i
        cur_flipped = next_flipped

    return chain


def tessellate_curve(curve, spacing=CURVE_SAMPLE_SPACING):
    """Return XYZ samples along a curve at ~spacing intervals.

    Straight lines get exactly 2 points. Curved elements use Evaluate()
    at finer intervals for smooth boundaries. Falls back to Tessellate().
    """
    try:
        from Autodesk.Revit.DB import Line as _RvtLine
        if isinstance(curve, _RvtLine):
            return [curve.GetEndPoint(0), curve.GetEndPoint(1)]
    except Exception:
        pass

    default_pts = list(curve.Tessellate())
    arc_len = sum(
        math.sqrt((default_pts[i].X - default_pts[i-1].X) ** 2 +
                  (default_pts[i].Y - default_pts[i-1].Y) ** 2)
        for i in range(1, len(default_pts))
    )

    n = max(4, int(math.ceil(arc_len / spacing)))
    pts = []
    try:
        for i in range(n + 1):
            t = float(i) / n
            pts.append(curve.Evaluate(t, True))
    except Exception:
        pts = []

    return pts if len(pts) >= 2 else default_pts


def unit_2d(dx, dy):
    """Normalise a 2D vector. Returns None if it is degenerate."""
    L = math.sqrt(dx * dx + dy * dy)
    if L < EPS:
        return None
    return dx / L, dy / L


# =============================================================================
# REVIT-TYPED: BOUNDARY LOOP
# =============================================================================

def chain_endpoints(chain):
    """Ordered (start, end) XYZ pair per chain link, honouring the flip flag."""
    out = []
    for elem, flipped in chain:
        c = elem.GeometryCurve
        p0 = c.GetEndPoint(1 if flipped else 0)
        p1 = c.GetEndPoint(0 if flipped else 1)
        out.append((p0, p1))
    return out


def find_closure_gaps(chain, tol=CLOSURE_TOL):
    """Gaps in a chain that is meant to be a closed loop.

    Returns [(link_index, gap_ft, x, y), ...] for every joint wider than tol,
    including the wrap-around joint from the last link back to the first.
    An empty list means the loop closes within tolerance.
    """
    ends = chain_endpoints(chain)
    if not ends:
        return [(0, float('inf'), 0.0, 0.0)]

    gaps = []
    n = len(ends)
    for i in range(n):
        tail = ends[i][1]
        head = ends[(i + 1) % n][0]
        d = tail.DistanceTo(head)
        if d > tol:
            gaps.append((i, d, tail.X, tail.Y))
    return gaps


def chain_joints_xy(chain):
    """Snapped (x, y) joint positions -- joints[i] joins link i to link i+1.

    build_boundary_loop and boundary_points_xy must agree on these, or the
    tessellated ring drifts off the floor Revit actually builds and the
    boundary shape points get rejected.
    """
    ends = chain_endpoints(chain)
    n = len(ends)
    joints = []
    for i in range(n):
        tail = ends[i][1]
        head = ends[(i + 1) % n][0]
        joints.append(((tail.X + head.X) / 2.0, (tail.Y + head.Y) / 2.0))
    return joints


def boundary_points_xy(chain, spacing=CURVE_SAMPLE_SPACING):
    """Tessellate a closed chain into a de-duplicated open ring of (x, y).

    The ring is NOT repeated at the end -- poly[-1] joins back to poly[0].
    """
    joints = chain_joints_xy(chain)
    n = len(chain)

    poly = []
    for i in range(n):
        elem, flipped = chain[i]
        tess = tessellate_curve(elem.GeometryCurve, spacing)
        if flipped:
            tess = list(reversed(tess))

        # Same snapped ends as build_boundary_loop, original shape in between.
        pts = [joints[i - 1]]
        pts.extend((p.X, p.Y) for p in tess[1:-1])
        pts.append(joints[i])

        for xy in pts:
            if poly:
                px, py = poly[-1]
                if (xy[0] - px) ** 2 + (xy[1] - py) ** 2 < 1e-12:
                    continue
            poly.append(xy)

    # Drop a duplicated closing point if the chain wrapped exactly.
    if len(poly) > 1:
        fx, fy = poly[0]
        lx, ly = poly[-1]
        if (lx - fx) ** 2 + (ly - fy) ** 2 < 1e-12:
            poly.pop()

    return poly


def build_boundary_loop(chain, level_z, polygonise=False,
                        spacing=CURVE_SAMPLE_SPACING):
    """Assemble a flat, closed CurveLoop at level_z from a sorted chain.

    Endpoints are snapped to the midpoint of each joint, so sub-tolerance gaps
    in the user's linework cannot make CurveLoop.Append throw. When polygonise
    is True every curve is replaced by its tessellated polyline -- the fallback
    if DrawPoint turns out to misbehave on curved floor edges.
    """
    from Autodesk.Revit.DB import Arc, CurveLoop, Line, XYZ

    MIN_EDGE = 1e-4
    loop = CurveLoop()

    n = len(chain)
    joints = [XYZ(x, y, level_z) for x, y in chain_joints_xy(chain)]

    def _append(a, b):
        if a.DistanceTo(b) >= MIN_EDGE:
            loop.Append(Line.CreateBound(a, b))

    def _append_polyline(curve, flipped, start, end):
        tess = tessellate_curve(curve, spacing)
        if flipped:
            tess = list(reversed(tess))
        pts = [start]
        for p in tess[1:-1]:
            pts.append(XYZ(p.X, p.Y, level_z))
        pts.append(end)
        for j in range(len(pts) - 1):
            _append(pts[j], pts[j + 1])

    for i in range(n):
        elem, flipped = chain[i]
        curve = elem.GeometryCurve
        start = joints[i - 1]          # joint before this link (wraps at i == 0)
        end   = joints[i]

        try:
            is_line = isinstance(curve, Line)
        except Exception:
            is_line = False

        try:
            is_arc = isinstance(curve, Arc)
        except Exception:
            is_arc = False

        if is_line:
            _append(start, end)
            continue

        if polygonise:
            _append_polyline(curve, flipped, start, end)
            continue

        if is_arc:
            try:
                mid = curve.Evaluate(0.5, True)
                loop.Append(Arc.Create(start, end, XYZ(mid.X, mid.Y, level_z)))
                continue
            except Exception:
                _append_polyline(curve, flipped, start, end)
                continue

        # RB-6: Ellipses, splines, or other non-arc curves rejected when polygonise is False
        raise ValueError(
            'Outline segment {0} is a {1}. Only real circular arcs can be rebuilt '
            'as arcs; splines and ellipses must be polygonised or redrawn as arcs.'.format(
                i + 1, type(curve).__name__))

    return loop


# =============================================================================
# REVIT-TYPED: SLOPE AXIS
# =============================================================================

def axis_from_chain(chain):
    """Reduce a sorted chain of straight lines to a slope axis.

    Returns (origin_xy, dir_xy, seg_lengths, error) where error is None on
    success or a plain-language sentence naming what is wrong. V1 accepts a
    straight axis only: every link must be a Line, and all links must run in
    the same direction, connect end-to-end without gaps, and be collinear.
    """
    if not chain:
        return None, None, [], 'No slope axis lines were picked.'

    for i, (elem, _flipped) in enumerate(chain):
        c = elem.GeometryCurve
        try:
            from Autodesk.Revit.DB import Line
            straight = isinstance(c, Line)
        except Exception:
            straight = getattr(c, '__class__', None).__name__ in ('Line', 'MockLine') or hasattr(c, 'GetEndPoint')

        if not straight:
            return None, None, [], (
                'Slope axis segment {0} is curved. Ramp Builder can only slope '
                'along a straight axis at the moment -- build a turning ramp as '
                'two straight ramps meeting at a landing.'.format(i + 1))

    ends = chain_endpoints(chain)

    origin = (ends[0][0].X, ends[0][0].Y)
    first = unit_2d(ends[0][1].X - ends[0][0].X, ends[0][1].Y - ends[0][0].Y)
    if first is None:
        return None, None, [], 'The first slope axis segment has zero length.'

    seg_lengths = []
    cos_tol = math.cos(math.radians(PARALLEL_TOL_DEG))

    for i, (p0, p1) in enumerate(ends):
        d = unit_2d(p1.X - p0.X, p1.Y - p0.Y)
        if d is None:
            return None, None, [], (
                'Slope axis segment {0} has zero length.'.format(i + 1))
        dot = d[0] * first[0] + d[1] * first[1]
        if dot < cos_tol:
            ang = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            return None, None, [], (
                'Slope axis segment {0} runs {1:.1f} degrees off the first '
                'segment. Every axis segment has to be in line with the others '
                '-- they mark where one slope ends and the next begins, not a '
                'change of direction.'.format(i + 1, ang))

        # Endpoint continuity with previous segment
        if i > 0:
            prev_tail = ends[i - 1][1]
            gap = math.sqrt((p0.X - prev_tail.X) ** 2 + (p0.Y - prev_tail.Y) ** 2)
            if gap > CLOSURE_TOL:
                return None, None, [], (
                    'Slope axis segments {0} and {1} do not meet end-to-end '
                    '(gap of {2:.2f} ft). Axis segments must be continuous.'.format(
                        i, i + 1, gap))

        # Collinearity with the first segment (perpendicular offset from origin line)
        off0 = abs(offset(p0.X, p0.Y, origin, first))
        off1 = abs(offset(p1.X, p1.Y, origin, first))
        if max(off0, off1) > CLOSURE_TOL:
            return None, None, [], (
                'Slope axis segment {0} is displaced {1:.2f} ft off the axis '
                'line. All slope axis segments must be collinear.'.format(
                    i + 1, max(off0, off1)))

        seg_lengths.append(
            math.sqrt((p1.X - p0.X) ** 2 + (p1.Y - p0.Y) ** 2))

    return origin, first, seg_lengths, None


def find_tight_corner(raw, tangents, off_l, off_r, sample_spacing=CURVE_SAMPLE_SPACING):
    """Return (index, needed_len, available_len) for the first corner whose
    inside boundary folds back on itself, or None if every corner fits.

    At a vertex turning through angle t, the inside offset edge eats
    `offset * tan(t / 2)` off each adjoining segment. If that exceeds the
    segment length the offset polyline reverses direction and the floor
    boundary self-intersects, which Floor.Create rejects.
    """
    for i in range(1, len(raw) - 1):
        t_in, t_out = tangents[i]
        cross = t_in[0] * t_out[1] - t_in[1] * t_out[0]
        dot   = t_in[0] * t_out[0] + t_in[1] * t_out[1]
        turn  = abs(math.atan2(cross, dot))
        if turn < 1e-6:
            continue

        # RB-7: Inside of the turn:
        # In _build_path_data, left_pts subtracts nx,ny and right_pts adds nx,ny.
        # nx,ny is normal to the left (+90 deg), so right_pts (+nx,+ny) is to the left,
        # and left_pts (-nx,-ny) is to the right.
        # For a left turn (cross > 0), the inside of the turn is to the left,
        # which corresponds to off_r.
        # For a right turn (cross < 0), the inside of the turn is to the right,
        # which corresponds to off_l.
        inner = off_r if cross > 0 else off_l
        if inner < 1e-9:
            continue

        p_prev = raw[i - 1]
        p_cur  = raw[i]
        p_next = raw[i + 1]
        d_prev = math.sqrt((p_cur.X - p_prev.X) ** 2 + (p_cur.Y - p_prev.Y) ** 2)
        d_next = math.sqrt((p_next.X - p_cur.X) ** 2 + (p_next.Y - p_cur.Y) ** 2)

        # Only judge real straight-line corners. On a tessellated curve the
        # adjoining segments are one sample step long, which says nothing about
        # how much run is actually available.
        if min(d_prev, d_next) < sample_spacing * 1.5:
            continue

        needed = inner * math.tan(min(turn, math.pi - 1e-6) / 2.0)
        avail  = min(d_prev, d_next)
        if needed > avail:
            return i, needed, avail

    return None


# =============================================================================
# PURE MATHS: STATION AND PROFILE
# =============================================================================

def station(x, y, origin, direction):
    """Distance of (x, y) along the axis, measured from origin."""
    return (x - origin[0]) * direction[0] + (y - origin[1]) * direction[1]


def offset(x, y, origin, direction):
    """Signed distance of (x, y) across the axis (left of the axis positive)."""
    return -(x - origin[0]) * direction[1] + (y - origin[1]) * direction[0]


def station_range(poly, origin, direction):
    """(min, max) station over a polygon ring."""
    ss = [station(x, y, origin, direction) for x, y in poly]
    return min(ss), max(ss)


class Profile(object):
    """Piecewise-linear elevation as a function of station."""

    def __init__(self, seg_lengths, slopes, z_start, clamp_outside=False):
        self.slopes = list(slopes)
        self.clamp_outside = clamp_outside

        self.breaks = [0.0]
        for L in seg_lengths:
            self.breaks.append(self.breaks[-1] + L)

        self.elevs = [z_start]
        for L, m in zip(seg_lengths, self.slopes):
            self.elevs.append(self.elevs[-1] + L * m)

    @property
    def total_rise(self):
        return self.elevs[-1] - self.elevs[0]

    @property
    def total_length(self):
        return self.breaks[-1]

    def interior_breaks(self):
        """Stations where the slope changes -- the crease lines."""
        return self.breaks[1:-1]

    def z_at(self, s):
        if s <= self.breaks[0]:
            if self.clamp_outside:
                return self.elevs[0]
            return self.elevs[0] + (s - self.breaks[0]) * self.slopes[0]
        if s >= self.breaks[-1]:
            if self.clamp_outside:
                return self.elevs[-1]
            return self.elevs[-1] + (s - self.breaks[-1]) * self.slopes[-1]
        for i in range(len(self.slopes)):
            if s <= self.breaks[i + 1]:
                return self.elevs[i] + (s - self.breaks[i]) * self.slopes[i]
        return self.elevs[-1]


def solve_auto_slope(seg_lengths, slopes, auto_index, target_rise):
    """Slope for the one 'Auto' row that makes the ramp land on target_rise.

    Returns (slope, error). slopes[auto_index] is ignored.
    """
    if auto_index < 0 or auto_index >= len(seg_lengths):
        return None, 'No segment is marked Auto.'
    L = seg_lengths[auto_index]
    if L < EPS:
        return None, ('The Auto segment has zero length, so no slope can be '
                      'solved for it.')
    fixed = sum(seg_lengths[i] * slopes[i]
                for i in range(len(seg_lengths)) if i != auto_index)
    return (target_rise - fixed) / L, None


def parse_slope(text):
    """Parse '12%', '1:8', '0.125', '-6%' to a dimensionless slope, or None."""
    if text is None:
        return None
    t = str(text).strip().lower().replace(',', '.')
    if not t:
        return None
    try:
        if t.endswith('%'):
            return float(t[:-1]) / 100.0
        if ':' in t:
            a, b = t.split(':', 1)
            a = float(a)
            b = float(b)
            if abs(b) < EPS:
                return None
            return a / b
        return float(t)
    except (ValueError, TypeError):
        return None


def format_slope(m):
    """'12.5%  (1:8.0)' -- the two ways ramp slopes get quoted."""
    if abs(m) < 1e-6:
        return '0.0%  (flat)'
    return '{0:.1f}%  (1:{1:.1f})'.format(m * 100.0, 1.0 / abs(m))


# =============================================================================
# PURE MATHS: POINT PLACEMENT
# =============================================================================

def insert_break_points(poly, origin, direction, break_stations):
    """Split boundary edges wherever they cross a slope-change station.

    Returns a new ring. Without these exact points Revit triangulates across
    the slope break and rounds the crease off.
    """
    if not break_stations or len(poly) < 3:
        return list(poly)

    n = len(poly)
    out = []
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        out.append((ax, ay))

        sa = station(ax, ay, origin, direction)
        sb = station(bx, by, origin, direction)
        if abs(sb - sa) < EPS:
            continue

        hits = []
        for s in break_stations:
            lo, hi = (sa, sb) if sa < sb else (sb, sa)
            if not (lo < s < hi):
                continue
            u = (s - sa) / (sb - sa)
            if u <= EPS or u >= 1.0 - EPS:
                continue
            hits.append(u)

        for u in sorted(hits):
            out.append((ax + u * (bx - ax), ay + u * (by - ay)))

    return out


def point_in_polygon(x, y, poly):
    """Ray-cast even-odd test against a closed ring of (x, y)."""
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xc = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < xc:
                inside = not inside
        j = i
    return inside


def rib_spans(poly, origin, direction, s):
    """Inside spans of the ramp on the rib line at station s.

    Returns [(t_start, t_end), ...] as offsets across the axis. Uses a
    half-open crossing rule so a vertex sitting exactly on the rib is counted
    once, not twice.
    """
    crossings = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        sa = station(ax, ay, origin, direction) - s
        sb = station(bx, by, origin, direction) - s

        if (sa <= 0.0 < sb) or (sb <= 0.0 < sa):
            u = sa / (sa - sb)
            cx = ax + u * (bx - ax)
            cy = ay + u * (by - ay)
            crossings.append(offset(cx, cy, origin, direction))

    crossings.sort()
    spans = []
    for i in range(0, len(crossings) - 1, 2):
        spans.append((crossings[i], crossings[i + 1]))
    return spans


def rib_stations(poly, origin, direction, break_stations, spacing=RIB_SPACING):
    """Stations to lay interior rib rows on: every break, plus a regular grid."""
    s_min, s_max = station_range(poly, origin, direction)
    span = s_max - s_min
    if span < EPS:
        return []

    out = set()
    for s in break_stations:
        if s_min + EPS < s < s_max - EPS:
            out.add(round(s, 9))

    # At least two divisions, so even a short ramp gets one interior rib row
    # (and therefore a measurable width).
    n = max(2, int(math.ceil(span / spacing)))
    for i in range(1, n):
        out.add(round(s_min + span * float(i) / n, 9))

    return sorted(out)


def collect_interior_points(poly, origin, direction, break_stations,
                            rib_spacing=RIB_SPACING,
                            point_spacing=RIB_POINT_SPACING,
                            keepout=EDGE_KEEPOUT):
    """Interior sample points plus the narrowest measured width.

    Returns ([(x, y, station), ...], min_width). min_width is None when the
    ramp never resolves to a span, which means the axis misses the boundary.
    """
    pts = []
    min_width = None

    for s in rib_stations(poly, origin, direction, break_stations, rib_spacing):
        spans = rib_spans(poly, origin, direction, s)
        if not spans:
            continue

        narrowest = min(b - a for a, b in spans)
        if min_width is None or narrowest < min_width:
            min_width = narrowest

        bx = origin[0] + direction[0] * s
        by = origin[1] + direction[1] * s
        nx, ny = -direction[1], direction[0]

        for t0, t1 in spans:
            lo = t0 + keepout
            hi = t1 - keepout
            if hi <= lo:
                continue
            k = max(1, int(math.ceil((hi - lo) / point_spacing)))
            for i in range(k + 1):
                t = lo + (hi - lo) * float(i) / k
                pts.append((bx + nx * t, by + ny * t, s))

    return pts, min_width
