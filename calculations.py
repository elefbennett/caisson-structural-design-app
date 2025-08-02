"""
Core calculation engine for the Caisson structural design application.

This module provides functions to evaluate user inputs and compute
structural capacities using the same logic as the original Excel workbook
`20240822 Caisson Structural Design_LB.xlsm`. The calculation engine is
split into two parts:

1.  update_values – a direct translation of the VBA macro contained in
    the workbook. This function performs the non-linear sectional analysis
    required to compute the neutral axis depth, compression block size,
    forces, moments and the strength-reduction factor ϕ. It writes its
    results back into a context dictionary keyed by Excel cell address.

2.  evaluate_formulas – a placeholder for a custom formula evaluator.
    The Excel workbook contains over 300 formulas which must be ported to
    Python. A complete implementation would parse each Excel formula,
    resolve named ranges, perform lookups in the rebar table, and execute
    logical expressions (IF/AND/OR) to reproduce the spreadsheet’s behaviour.
    A simple example of how such a translator might be implemented is
    provided in the `extracted_logic_and_formulas.md` document.

The context dictionary represents the state of the spreadsheet. Keys are
cell addresses (e.g., 'D12'), and values are either user-inputs, computed
values, or strings. Named ranges are not used directly in this module; it
is the responsibility of the calling code or the formula evaluator to map
names to cells.
"""

from __future__ import annotations

import math
from typing import Dict, Any, Tuple

# === REBAR TABLES =======================================================

# US Bar Table (ASTM/A615, ACI 318-19)
REBAR_TABLE_US: Dict[str, Dict[str, float]] = {
    '#3':  {'area': 0.11, 'diameter': 0.375},
    '#4':  {'area': 0.20, 'diameter': 0.500},
    '#5':  {'area': 0.31, 'diameter': 0.625},
    '#6':  {'area': 0.44, 'diameter': 0.750},
    '#7':  {'area': 0.60, 'diameter': 0.875},
    '#8':  {'area': 0.79, 'diameter': 1.000},
    '#9':  {'area': 1.00, 'diameter': 1.128},
    '#10': {'area': 1.27, 'diameter': 1.270},
    '#11': {'area': 1.56, 'diameter': 1.410},
    '#14': {'area': 2.25, 'diameter': 1.693},
    '#18': {'area': 4.00, 'diameter': 2.257},
}

# Canadian Bar Table (CSA G30.18)
REBAR_TABLE_CANADIAN = {
    '10M': {'area': 0.20, 'diameter': 0.441},
    '15M': {'area': 0.31, 'diameter': 0.618},
    '20M': {'area': 0.51, 'diameter': 0.787},
    '25M': {'area': 0.79, 'diameter': 0.984},
    '30M': {'area': 1.18, 'diameter': 1.181},
    '35M': {'area': 1.56, 'diameter': 1.378},
    '45M': {'area': 2.55, 'diameter': 1.772},
    '55M': {'area': 4.00, 'diameter': 2.205},
}

# European Bar Table (EN 1992-1-1, “Ø” = diameter in mm)
REBAR_TABLE_EUROPEAN = {
    'Ø8': {'area': 0.079, 'diameter': 0.315},
    'Ø10': {'area': 0.122, 'diameter': 0.394},
    'Ø12': {'area': 0.177, 'diameter': 0.472},
    'Ø16': {'area': 0.314, 'diameter': 0.630},
    'Ø20': {'area': 0.503, 'diameter': 0.787},
    'Ø25': {'area': 0.767, 'diameter': 0.984},
    'Ø32': {'area': 1.267, 'diameter': 1.260},
}

def get_rebar_properties(size: str, units: str = 'US') -> Tuple[float, float]:
    """Return the nominal area and diameter for a given bar designation and units."""
    units = units.strip().lower()
    size = size.strip().upper()
    if units == 'us':
        if not size.startswith('#'):
            size = f'#{size}'
        props = REBAR_TABLE_US.get(size)
    elif units == 'canadian':
        props = REBAR_TABLE_CANADIAN.get(size)
    elif units == 'european':
        props = REBAR_TABLE_EUROPEAN.get(size)
    else:
        raise ValueError(f"Unsupported rebar units: {units}")
    if props is None:
        raise ValueError(f"Unknown {units} bar size: {size}")
    return props['area'], props['diameter']

def compute_reinforcement_area(num_bundles: int, bars_per_bundle: int,
                               bar_area: float) -> float:
    """Compute the total longitudinal steel area."""
    return float(num_bundles) * float(bars_per_bundle) * float(bar_area)

def compute_reinforcement_ratio(num_bundles_e: int, bars_per_bundle_e: int, area_e: float,
                                num_bundles_f: int, bars_per_bundle_f: int, area_f: float,
                                diameter: float) -> float:
    """Compute the reinforcement ratio (ρ) as a fraction."""
    total_area = (num_bundles_e * bars_per_bundle_e * area_e) + (num_bundles_f * bars_per_bundle_f * area_f)
    gross_area = math.pi * (diameter ** 2) / 4.0
    if gross_area == 0:
        return 0.0
    return total_area / gross_area

def compute_shear_strength(f_c_psi: float, fy_psi: float, diameter: float,
                           lat_bar_area: float, lat_spacing: float,
                           num_lat_legs: int = 2, phi_v: float = 0.75) -> Dict[str, float]:
    """Compute shear strength parameters for the caisson section."""
    d = 0.8 * diameter  # Effective depth (in)
    b_w = diameter      # Web width for circular section (in)
    V_c = 2.0 * math.sqrt(f_c_psi) * b_w * d / 1000.0  # Concrete contribution (kips)
    A_v = float(num_lat_legs) * lat_bar_area
    if lat_spacing <= 0:
        V_s = 0.0
    else:
        V_s = (A_v * fy_psi * d) / (lat_spacing * 1000.0)
    V_n = V_c + V_s
    phi_Vn = phi_v * V_n
    return {
        'd': d,
        'b_w': b_w,
        'V_c': V_c,
        'V_s': V_s,
        'V_n': V_n,
        'phi_Vn': phi_Vn,
    }

def update_values(context: Dict[str, Any]) -> None:
    """Update context with results of the non-linear sectional analysis."""
    Pi   = 3.1416
    Dia  = float(context['D12'])
    r    = Dia / 2.0
    c    = Dia / 3.0  # initial guess for neutral axis depth
    f_c  = float(context['D17'])
    E    = float(context['D16'])
    fy   = float(context['D14'])
    beta = float(context['D18'])
    eps_limit = float(context['D15'])

    # bar properties from formulas (must be evaluated before calling this function)
    EbarA = float(context['D20'])
    EbarD = float(context['D21'])
    FbarA = float(context['D24'])
    FbarD = float(context['D25'])
    latD  = float(context['D30'])
    cover = float(context['D31'])
    numE  = int(context['D22'])
    numF  = int(context['D26'])
    Ebun  = context['H19']
    Fbun  = context['H23']

    # adjust bar areas and diameters when bundled
    if Ebun == 'Yes':
        EbarA *= float(context['K19'])
        EbarD  = math.sqrt(EbarA * 4.0 / Pi)
    if Fbun == 'Yes':
        FbarA *= float(context['K23'])
        FbarD  = math.sqrt(FbarA * 4.0 / Pi)

    yEedge = cover + latD + EbarD / 2.0
    yFedge = cover + latD + FbarD / 2.0
    radE = Pi / numE if numE else 0.0
    radF = Pi / numF if numF else 0.0

    while True:
        a = beta * c
        if a > r:
            theta = 2.0 * math.acos((a - r) / r)
            A_c = r**2 * Pi - r**2 * (theta - math.sin(theta)) / 2.0
        else:
            theta = 2.0 * math.acos((r - a) / r)
            A_c = r**2 * (theta - math.sin(theta)) / 2.0
        FT = 0.0
        fc = 0.0
        MT = 0.0
        MC = 0.0
        strain_max = 0.0

        # Earth‑side bars
        for i in range(numE):
            x = r + (r - yEedge) * math.sin(i * radE)
            strain = 0.003 / c * (c - x)
            if strain > 0:  # compression
                if x < a:
                    A_c -= EbarA
                stress = min(fy, E * strain)
                fc += stress * EbarA
                MC += stress * EbarA * (r - yEedge) * math.sin(i * radE)
            else:  # tension
                stress = max(-fy, E * strain)
                FT += stress * EbarA
                MT += stress * EbarA * (r - yEedge) * math.sin(i * radE)
                if strain < strain_max:
                    strain_max = strain

        # Free‑side bars
        for i in range(numF):
            x = r - (r - yFedge) * math.sin(i * radF)
            strain = 0.003 / c * (c - x)
            if strain > 0:
                if x < a:
                    A_c -= FbarA
                stress = min(fy, E * strain)
                fc += stress * FbarA
                MC += stress * FbarA * (r - yFedge) * math.sin(i * radF)
            else:
                stress = max(-fy, E * strain)
                FT += stress * FbarA
                MT += stress * FbarA * (r - yFedge) * math.sin(i * radF)

        A_check = -FT - fc
        ybar = 4.0 * r * (math.sin(theta/2.0))**3 / (3.0 * (theta - math.sin(theta)))
        fc += 0.85 * f_c * A_c
        MC += 0.85 * f_c * A_c * ybar
        M_N = MC - MT

        phic = float(context['D28'])
        if -strain_max <= eps_limit:
            phi = phic
        elif -strain_max >= eps_limit + 0.003:
            phi = 0.9
        elif math.isclose(phic, 0.65, abs_tol=1e-6):
            phi = phic + 0.25 * (-strain_max - eps_limit) / 0.003
        else:
            phi = phic + 0.15 * (-strain_max - eps_limit) / 0.003

        context['D34'] = phi
        context['D35'] = phi * M_N / 12.0  # in·lb to ft·lb

        A_check_adj = A_check / (0.85 * f_c)
        if A_check_adj > A_c:
            c += Dia * 0.0005
        else:
            c -= Dia * 0.0005
        if 0.995 < A_c / A_check_adj < 1.005:
            break

    context['T112'] = c
    context['T113'] = a
    context['T114'] = A_c
    context['T115'] = fc
    context['T116'] = FT
    context['T118'] = MT
    context['T119'] = MC
    context['T120'] = M_N
    context['T123'] = -strain_max

def evaluate_formulas(context: Dict[str, Any]) -> None:
    """Placeholder for formula evaluation."""
    raise NotImplementedError(
        "Formula evaluation has not yet been implemented.  "
        "Please refer to the documentation for guidance on porting Excel formulas."
    )
