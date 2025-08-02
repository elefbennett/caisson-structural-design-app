"""
Enhanced Streamlit interface for the Caisson structural design calculator.

This user interface has been reworked to mirror the layout, grouping and
terminology of the original Excel workbook (see the supplied
screenshots).  All inputs and outputs are presented in the same order
with accompanying units and ACI code references.  Where the workbook
relies on hidden lookup tables (e.g., for rebar dimensions) the
interface performs those lookups automatically using helper functions
from ``calculations.py``.

To run the application execute ``streamlit run ui.py`` from the
command line.
"""

from __future__ import annotations

import streamlit as st
from calculations import (
    update_values,
    get_rebar_properties,
    compute_reinforcement_area,
    compute_reinforcement_ratio,
    compute_shear_strength,
    REBAR_TABLE_US,
    REBAR_TABLE_CANADIAN,
    REBAR_TABLE_EUROPEAN,
)
import math

def main() -> None:
    """Render the Streamlit user interface."""
    st.set_page_config(page_title="Caisson Structural Design", layout="centered")
    st.title("Caisson Structural Design")

    st.markdown(
        """
        Use this section to input pier properties.  All boxes requiring
        user input are highlighted.  Click **Calculate** to view
        results.  Results will not be updated with new values until
        calculations are rerun.  Notes and ACI references are provided
        alongside each field to aid verification.
        """
    )

    # -- Section: Design Loads -------------------------------------------------
    st.subheader("Design Loads")
    design_shear = st.number_input(
        "Design Shear (kip)", value=10.0, step=0.1, min_value=0.0,
        help="Applied shear demand on the caisson in kips."
    )
    design_moment = st.number_input(
        "Design moment (kip‑ft)", value=19.0, step=0.1, min_value=0.0,
        help="Applied overturning moment on the caisson in kip‑feet."
    )

    # -- Section: Input Parameters -------------------------------------------
    st.subheader("Input Parameters")
    context: dict[str, float | str] = {}

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Seismic Design Category")
    cols[1].markdown("SDC")
    sdc = cols[2].selectbox(
        "", options=['A', 'B', 'C', 'D', 'E', 'F'], index=4,
        help="Select the seismic design category for the project."
    )
    context['SDC'] = sdc

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Component of SFRS?")
    cols[1].markdown("")
    sfrs_component = cols[2].selectbox(
        "", options=['No', 'Yes'], index=1,
        help="Indicate whether the caisson is part of the seismic force resisting system."
    )
    context['SFRS'] = sfrs_component

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Pier Diameter")
    cols[1].markdown("D")
    pier_diameter = cols[2].number_input(
        "", value=30.0, min_value=12.0, step=1.0,
        help="Diameter of the drilled shaft in inches."
    )
    context['D12'] = pier_diameter

    pier_radius = pier_diameter / 2.0
    cols = st.columns([3, 1, 2])
    cols[0].markdown("Pier Radius")
    cols[1].markdown("r")
    cols[2].markdown(f"{pier_radius:.2f} in")
    context['PierRadius'] = pier_radius

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Steel Yield Strength")
    cols[1].markdown("$f_{\!y}$")
    fy_ksi = cols[2].number_input(
        "", value=60.0, min_value=40.0, step=5.0,
        help="Yield strength of longitudinal reinforcement (ksi)."
    )
    context['D14'] = fy_ksi * 1000.0

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Steel Strain Limit")
    cols[1].markdown("$\epsilon_t$")
    steel_strain_limit = cols[2].number_input(
        "", value=0.0021, min_value=0.0010, max_value=0.0100, step=0.0001,
        format="%.4f",
        help="Limit strain for tension controlled sections (per ACI 318‑19 §21.2.2.1)."
    )
    context['D15'] = steel_strain_limit

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Steel Modulus of Elas.")
    cols[1].markdown("$E_s$")
    Es_ksi = cols[2].number_input(
        "", value=29.0, min_value=25.0, max_value=30.0, step=0.5,
        help="Elastic modulus of reinforcing steel (ksi).  Per ACI 318‑19 the maximum permitted value for calculations is 29 ksi."
    )
    context['D16'] = Es_ksi * 1000.0  # convert to psi

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Concrete Strength")
    cols[1].markdown("$f'_{\!c}$")
    fc_ksi = cols[2].number_input(
        "", value=4.0, min_value=2.0, max_value=10.0, step=0.5,
        help="Specified compressive strength of concrete (ksi)."
    )
    context['D17'] = fc_ksi * 1000.0

    cols = st.columns([3, 1, 2])
    cols[0].markdown("Depth ratio for equivalent conc stress block")
    cols[1].markdown(r"$\beta_1$")
    beta1 = cols[2].number_input(
        "", value=0.85, min_value=0.65, max_value=0.85, step=0.05,
        help="Stress block depth factor β₁ (ACI 318‑19 Table 22.2.2.4.3)."
    )
    context['D18'] = beta1

    st.markdown("---")

    # --------- UNIT SELECTION & REBAR TABLE CHOICE -------------
    st.markdown("**Unit Selection**")
    unit_options = ['US', 'Canadian', 'European']
    selected_unit = st.selectbox(
        "Rebar Units",
        options=unit_options,
        index=0,
        help="Choose the system of rebar designations."
    )
    if selected_unit == 'US':
        rebar_table = REBAR_TABLE_US
    elif selected_unit == 'Canadian':
        rebar_table = REBAR_TABLE_CANADIAN
    elif selected_unit == 'European':
        rebar_table = REBAR_TABLE_EUROPEAN
    rebar_sizes = list(rebar_table.keys())

    st.markdown("**Longitudinal Reinforcement**")

    # ---------------------------------------------------------------------
    # Earth side reinforcement
    st.markdown("*Earth Side* **Reinforcement**")
    e_cols = st.columns([3, 1, 2, 3])
    e_cols[0].markdown("Earth Side Bar Size")
    e_cols[1].markdown("$\text{Sz}_{\!E}$")
    earth_bar_size = e_cols[2].selectbox(
        "",
        options=rebar_sizes,
        index=0,
        help="Select the designation of the longitudinal bars on the earth side."
    )
    earth_area, earth_dia = get_rebar_properties(earth_bar_size, selected_unit)
    context['D20'] = earth_area
    context['D21'] = earth_dia
    e_cols[3].markdown(f"Area = {earth_area:.3f} in²\n\nDia = {earth_dia:.3f} in")

    bund_cols = st.columns([3, 1, 2, 2, 2])
    bund_cols[0].markdown("Earth Side Bundled?")
    bund_cols[1].markdown("")
    earth_bundled = bund_cols[2].selectbox(
        "",
        options=["No", "Yes"],
        index=0,
        help="Indicate whether the earth side bars are bundled (ACI 318‑19 §25.6.1.6)."
    )
    context['H19'] = earth_bundled

    if earth_bundled == "Yes":
        bars_per_bundle_e = int(bund_cols[3].number_input(
            "Bars/Bundle", min_value=2, max_value=6, value=3, step=1,
            help="Number of bars in each bundle on the earth side.  Per ACI 318‑19 §25.6.1.6."
        ))
    else:
        bars_per_bundle_e = 1
        bund_cols[3].markdown("Bars/Bundle: 1")
    context['K19'] = bars_per_bundle_e

    num_bundles_e = int(bund_cols[4].number_input(
        "# of Bundles", min_value=1, value=4, step=1,
        help="Number of bundles placed around the earth side.  Minimum number of longitudinal bars is 4 (ACI 318‑19 §10.7.3.1)."
    ))
    context['D22'] = num_bundles_e

    bundle_area_e = bars_per_bundle_e * earth_area
    eq_dia_e = math.sqrt(bundle_area_e * 4.0 / math.pi)
    max_bundles_e = max(1, int((pier_diameter / 2.0) / eq_dia_e) - 1)
    if num_bundles_e > 1:
        bar_spacing_e = (math.pi * (pier_diameter / 2.0) - eq_dia_e) / (num_bundles_e - 1)
    else:
        bar_spacing_e = 0.0
    st.markdown(
        f"Max No. Bundles = {max_bundles_e}<br>"
        f"Bundle Eq. Dia: {eq_dia_e:.2f} in, per ACI 318‑19 §25.6.1.6<br>"
        f"Bar spacing: {bar_spacing_e:.1f} in",
        unsafe_allow_html=True,
    )

    # ---------------------------------------------------------------------
    # Free side reinforcement
    st.markdown("*Free Side* **Reinforcement**")
    f_cols = st.columns([3, 1, 2, 3])
    f_cols[0].markdown("Free Side Bar Size")
    f_cols[1].markdown("$\text{Sz}_{\!F}$")
    free_bar_size = f_cols[2].selectbox(
        "",
        options=rebar_sizes,
        index=0,
        help="Select the designation of the longitudinal bars on the free side."
    )
    free_area, free_dia = get_rebar_properties(free_bar_size, selected_unit)
    context['D24'] = free_area
    context['D25'] = free_dia
    f_cols[3].markdown(f"Area = {free_area:.3f} in²\n\nDia = {free_dia:.3f} in")

    bund_cols2 = st.columns([3, 1, 2, 2, 2])
    bund_cols2[0].markdown("Free Side Bundled?")
    bund_cols2[1].markdown("")
    free_bundled = bund_cols2[2].selectbox(
        "",
        options=["No", "Yes"],
        index=0,
        help="Indicate whether the free side bars are bundled (ACI 318‑19 §25.6.1.6)."
    )
    context['H23'] = free_bundled

    if free_bundled == "Yes":
        bars_per_bundle_f = int(bund_cols2[3].number_input(
            "Bars/Bundle", min_value=2, max_value=6, value=3, step=1,
            help="Number of bars in each bundle on the free side.  Per ACI 318‑19 §25.6.1.6."
        ))
    else:
        bars_per_bundle_f = 1
        bund_cols2[3].markdown("Bars/Bundle: 1")
    context['K23'] = bars_per_bundle_f

    num_bundles_f = int(bund_cols2[4].number_input(
        "# of Bundles", min_value=1, value=4, step=1,
        help="Number of bundles placed around the free side.  Minimum number of longitudinal bars is 4 (ACI 318‑19 §10.7.3.1)."
    ))
    context['D26'] = num_bundles_f

    bundle_area_f = bars_per_bundle_f * free_area
    eq_dia_f = math.sqrt(bundle_area_f * 4.0 / math.pi)
    max_bundles_f = max(1, int((pier_diameter / 2.0) / eq_dia_f) - 1)
    if num_bundles_f > 1:
        bar_spacing_f = (math.pi * (pier_diameter / 2.0) - eq_dia_f) / (num_bundles_f - 1)
    else:
        bar_spacing_f = 0.0
    st.markdown(
        f"Max No. Bundles = {max_bundles_f}<br>"
        f"Bundle Eq. Dia: {eq_dia_f:.2f} in, per ACI 318‑19 §25.6.1.6<br>"
        f"Bar spacing: {bar_spacing_f:.1f} in",
        unsafe_allow_html=True,
    )

    # ---------------------------------------------------------------------
    # Transverse reinforcement and additional parameters
    st.markdown("**Transverse Reinforcement and Additional Parameters**")
    tie_type = st.radio(
        "Tie or Spiral Reinforcement",
        options=["Tie", "Spiral"],
        index=0,
        help="Select the type of transverse reinforcement.  Only closed ties are supported in the shear calculation."
    )
    comp_reduction = st.number_input(
        "Compression reduction factor",
        value=0.65,
        min_value=0.50,
        max_value=0.75,
        step=0.01,
        help="Strength reduction factor φ_p used for compression controlled sections.  Typical values are 0.65 (ACI 318‑19 §21.2.2)."
    )
    context['D28'] = comp_reduction

    lat_cols = st.columns([3, 1, 2, 3])
    lat_cols[0].markdown("Lateral Reinforcement Bar Size")
    lat_cols[1].markdown("$\text{Sz}_{\!t}$")
    lat_bar_size = lat_cols[2].selectbox(
        "",
        options=rebar_sizes,
        index=0,
        help="Select the designation of the ties or spirals used for lateral reinforcement."
    )
    lat_area, lat_dia = get_rebar_properties(lat_bar_size, selected_unit)
    context['D30'] = lat_dia
    lat_cols[3].markdown(f"Area = {lat_area:.3f} in²\n\nDia = {lat_dia:.3f} in")

    clear_cover = st.number_input(
        "Clear Cover (in)",
        value=3.0,
        min_value=1.0,
        max_value=5.0,
        step=0.25,
        help="Distance from face of concrete to outer edge of ties.  Used to position the longitudinal bars."
    )
    context['D31'] = clear_cover

    lat_spacing = st.number_input(
        "Lateral tie spacing (in)",
        value=10.0,
        min_value=2.0,
        max_value=24.0,
        step=0.5,
        help="Center‑to‑center spacing of the ties along the column length.  See ACI 318‑19 §10.7 and §10.6 for limits."
    )

    st.markdown("---")

    # ---------------------------------------------------------------------
    # Compute derived quantities and perform design checks when the user
    # clicks the Calculate button.
    if st.button("Calculate"):
        area_e_total = compute_reinforcement_area(num_bundles_e, bars_per_bundle_e, earth_area)
        area_f_total = compute_reinforcement_area(num_bundles_f, bars_per_bundle_f, free_area)
        area_of_steel = area_e_total + area_f_total
        reinforcement_ratio = compute_reinforcement_ratio(
            num_bundles_e,
            bars_per_bundle_e,
            earth_area,
            num_bundles_f,
            bars_per_bundle_f,
            free_area,
            pier_diameter,
        )

        st.markdown(
            f"**Area of Steel:** {area_of_steel:.3f} in²  \(A_s\)\n"
            f"**Reinforcement Ratio:** {reinforcement_ratio*100:.2f}%  \(\rho\)\n",
            unsafe_allow_html=True,
        )

        if reinforcement_ratio < 0.015:
            tension_status = "below minimum reinforcement limit (0.15 %) – increase steel content"
        elif reinforcement_ratio > 0.04:
            tension_status = "above maximum reinforcement limit (4 %) – reduce steel content"
        else:
            tension_status = "between 1.5 % and 4 % – OK per ACI 318‑19 §10.6.1.1"
        st.info(tension_status)

        update_values(context)
        phi = context.get('D34', 0.0)
        phi_mn_ft_lb = context.get('D35', 0.0)

        st.markdown("**Nominal Moment**")
        st.markdown(
            f"ϕ = {phi:.3f},  ϕM_n = {phi_mn_ft_lb:.1f} kip·ft",
            unsafe_allow_html=True,
        )
        if phi_mn_ft_lb >= design_moment:
            st.success("Moment Capacity OK")
        else:
            st.error("Moment capacity is less than the applied design moment!")

        shear_results = compute_shear_strength(
            f_c_psi=context['D17'],
            fy_psi=context['D14'],
            diameter=pier_diameter,
            lat_bar_area=lat_area,
            lat_spacing=lat_spacing,
        )
        phi_vn = shear_results['phi_Vn']
        V_c = shear_results['V_c']
        V_s = shear_results['V_s']

        st.markdown("**Shear Capacity**")
        st.markdown(
            f"Concrete Shear V_c = {V_c:.1f} kip  \n"
            f"Steel Shear V_s = {V_s:.1f} kip  \n"
            f"Design Shear Capacity ϕV_n = {phi_vn:.1f} kip",
            unsafe_allow_html=True,
        )
        if phi_vn >= design_shear:
            st.success("Shear Capacity OK")
        else:
            st.error("Shear capacity is less than the applied design shear – check tie spacing and bar size.")


if __name__ == "__main__":
    main()
