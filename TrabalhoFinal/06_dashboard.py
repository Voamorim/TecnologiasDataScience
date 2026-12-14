import copy
import json
import pathlib
import urllib.request

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.metrics import classification_report, confusion_matrix, f1_score

st.set_page_config(
    page_title="Análise Eleitoral e Socioeconômica - MG 2026",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("Análise Eleitoral e Socioeconômica - MG 2026")
st.markdown("""
Dashboard desenvolvido para a disciplina de **Tecnologias para Data Science** (DCOMP/UFSJ) — Prof.ª Carolina Ribeiro Xavier.    
**Autores:** Nathan Mateus de Lima e Vítor Oliveira Amorim  
""")

st.sidebar.header("⚙️ Configurações e Filtros")
nome_usuario = st.sidebar.text_input("Seu Nome:", "Estudante DCOMP")
st.sidebar.write(f"Bem-vindo(a), **{nome_usuario}**!")

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data"

@st.cache_data(show_spinner="Carregando base consolidada...")
def carregar_dados() -> pd.DataFrame:
    df = pd.read_csv(DATA_PATH / "base_consolidada_mg_2026.csv")
    df["CO_MUNICIPIO_IBGE_STR"] = (
        pd.to_numeric(df["CO_MUNICIPIO_IBGE"], errors="coerce")
        .astype("Int64")
        .astype(str)
        .replace("<NA>", pd.NA)
    )
    df["MUNICIPIO_LABEL"] = df["NM_MUNICIPIO_CLEAN"].str.title()

    pct_cand_2 = df["pct_cand_2"] if "pct_cand_2" in df.columns else (100.0 - df["pct_cand_1"])
    df["margem_lula_pp"] = df["pct_cand_1"] - pct_cand_2
    df["vantagem_label"] = np.where(
        df["margem_lula_pp"] >= 0,
        "Lula +" + df["margem_lula_pp"].round(2).astype(str) + " p.p.",
        "Flávio Bolsonaro +" + df["margem_lula_pp"].abs().round(2).astype(str) + " p.p.",
    )
    return df


def _reorientar_anel(ring: list) -> list:
    area = sum(
        (ring[i][0] * ring[(i + 1) % len(ring)][1]) - (ring[(i + 1) % len(ring)][0] * ring[i][1])
        for i in range(len(ring))
    )
    return ring[::-1] if area > 0 else ring


@st.cache_data(show_spinner="Baixando malha geográfica do IBGE (MG)...")
def carregar_geojson_mg() -> tuple[dict, pd.DataFrame]:
    url = (
        "https://servicodados.ibge.gov.br/api/v3/malhas/estados/31"
        "?formato=application/vnd.geo+json&qualidade=minima&intrarregiao=municipio"
    )
    with urllib.request.urlopen(url) as response:
        geojson_mg = json.loads(response.read().decode("utf-8"))

    geojson_fix = copy.deepcopy(geojson_mg)
    centroides = []

    for feat in geojson_fix["features"]:
        geom = feat["geometry"]
        if geom["type"] == "Polygon":
            geom["coordinates"] = [_reorientar_anel(r) for r in geom["coordinates"]]
            coords = geom["coordinates"][0]
        elif geom["type"] == "MultiPolygon":
            geom["coordinates"] = [[_reorientar_anel(r) for r in poly] for poly in geom["coordinates"]]
            coords = max(geom["coordinates"], key=lambda p: len(p[0]))[0]
        else:
            coords = []

        cod = str(feat["properties"]["codarea"]).strip()
        if coords:
            centroides.append({
                "CO_MUNICIPIO_IBGE_STR": cod,
                "lon": np.mean([c[0] for c in coords]),
                "lat": np.mean([c[1] for c in coords]),
            })

    return geojson_fix, pd.DataFrame(centroides)


df_base = carregar_dados()
geojson_mg, df_centroides = carregar_geojson_mg()
df_completo = df_base.merge(df_centroides, on="CO_MUNICIPIO_IBGE_STR", how="left")

cand_1_nome = df_base["nome_cand_1"].dropna().iloc[0] if "nome_cand_1" in df_base.columns else "LULA"
cand_2_nome = df_base["nome_cand_2"].dropna().iloc[0] if "nome_cand_2" in df_base.columns else "FLAVIO BOLSONARO"

st.sidebar.title("Filtros de Análise")

vencedor_opcoes = ["Todos", cand_1_nome, cand_2_nome]
filtro_vencedor = st.sidebar.selectbox("Vencedor no Município", vencedor_opcoes)

min_bf, max_bf = float(df_completo["bf_por_voto"].min()), float(df_completo["bf_por_voto"].max())
faixa_bf = st.sidebar.slider(
    "Bolsa Família por Voto (R$)",
    min_value=min_bf,
    max_value=max_bf,
    value=(min_bf, max_bf),
    step=5.0,
)

municipios_disp = sorted(df_completo["MUNICIPIO_LABEL"].dropna().unique())
filtro_municipios = st.sidebar.multiselect(
    "Destacar Municípios Específicos (opcional)",
    options=municipios_disp,
)

df_filtrado = df_completo[
    (df_completo["bf_por_voto"].between(faixa_bf[0], faixa_bf[1], inclusive="both"))
].copy()

if filtro_vencedor != "Todos":
    df_filtrado = df_filtrado[df_filtrado["vencedor_municipio"] == filtro_vencedor]

if filtro_municipios:
    df_filtrado = df_filtrado[df_filtrado["MUNICIPIO_LABEL"].isin(filtro_municipios)]


st.title("Panorama Eleitoral e Socioeconômico de Minas Gerais (2026)")
st.markdown(
    "Integração de dados do **TSE** (votação municipal), **Bolsa Família** (transferência de renda) "
    "e **INEP** (evolução do IDEB 2023–2025)."
)

col1, col2, col3, col4 = st.columns(4)
total_votos_1 = int(df_filtrado["votos_cand_1"].sum())
total_votos_2 = int(df_filtrado["votos_cand_2"].sum())
total_geral = total_votos_1 + total_votos_2
pct_1_geral = (100 * total_votos_1 / total_geral) if total_geral > 0 else 0.0

col1.metric("Municípios Filtrados", f"{len(df_filtrado)} / {len(df_base)}")
col2.metric(f"Votos {cand_1_nome.title()}", f"{total_votos_1:,.0f}".replace(",", "."), f"{pct_1_geral:.2f}%")
col3.metric(
    f"Votos {cand_2_nome.title()}",
    f"{total_votos_2:,.0f}".replace(",", "."),
    f"{(100 - pct_1_geral) if total_geral > 0 else 0:.2f}%",
)
col4.metric(
    "Média BF por Voto",
    f"R$ {df_filtrado['bf_por_voto'].mean():.2f}" if not df_filtrado.empty else "N/A",
)

st.divider()

tab_mapa, tab_correlacao, tab_modelo, tab_dados = st.tabs([
    "Mapa Eleitoral",
    "Correlações (BF & IDEB)",
    "Modelo Preditivo",
    "Tabela e Exportação",
])

with tab_mapa:
    st.subheader("Distribuição Geográfica da Margem de Votos (p.p.)")
    df_mapa = df_filtrado.dropna(subset=["CO_MUNICIPIO_IBGE_STR", "lat", "lon"]).copy()

    if df_mapa.empty:
        st.warning("Nenhum município com geometria válida encontrado para os filtros selecionados.")
    else:
        escala_verde_vermelho = [
            [0.00, "#00441b"],
            [0.25, "#238b45"],
            [0.48, "#d9f0d3"],
            [0.50, "#f7f7f7"],
            [0.52, "#fee0d2"],
            [0.75, "#cb181d"],
            [1.00, "#67000d"],
        ]

        fig_mapa = px.choropleth(
            df_mapa,
            geojson=geojson_mg,
            locations="CO_MUNICIPIO_IBGE_STR",
            featureidkey="properties.codarea",
            color="margem_lula_pp",
            color_continuous_scale=escala_verde_vermelho,
            range_color=[-60, 60],
            hover_name="MUNICIPIO_LABEL",
            hover_data={
                "CO_MUNICIPIO_IBGE_STR": False,
                "margem_lula_pp": False,
                "vantagem_label": True,
                "pct_cand_1": ":.2f",
                "QT_APTOS": ":,.0f",
                "bf_por_voto": ":.2f",
                "ideb_af_2025": ":.1f",
            },
            labels={
                "vantagem_label": "Resultado",
                "pct_cand_1": f"% {cand_1_nome.title()}",
                "QT_APTOS": "Eleitores Aptos",
                "bf_por_voto": "BF/Voto (R$)",
                "ideb_af_2025": "IDEB AF (2025)",
            },
        )
        fig_mapa.update_geos(fitbounds="locations", visible=False)
        fig_mapa.update_layout(
            height=650,
            margin=dict(r=0, t=10, l=0, b=0),
            coloraxis_colorbar=dict(
                title="Vantagem (p.p.)",
                tickvals=[-60, -40, -20, 0, 20, 40, 60],
                ticktext=["Bolsonaro +60", "Bolsonaro +40", "Bolsonaro +20", "Empate", "Lula +20", "Lula +40", "Lula +60"],
            ),
        )
        st.plotly_chart(fig_mapa, use_container_width=True)

with tab_correlacao:
    c_left, c_right = st.columns(2)

    with c_left:
        st.subheader("Bolsa Família por Voto vs. % Votos Lula")
        df_scatter1 = df_filtrado.dropna(subset=["bf_por_voto", "pct_cand_1"])
        if len(df_scatter1) > 2:
            r_bf, p_bf = stats.pearsonr(df_scatter1["bf_por_voto"], df_scatter1["pct_cand_1"])
            st.caption(f"Correlação de Pearson: **r = {r_bf:.3f}** (p-valor = {p_bf:.2e})")

            fig_bf = px.scatter(
                df_scatter1,
                x="bf_por_voto",
                y="pct_cand_1",
                color="vencedor_municipio",
                size="QT_APTOS",
                hover_name="MUNICIPIO_LABEL",
                color_discrete_map={cand_1_nome: "#cb181d", cand_2_nome: "#238b45"},
                labels={
                    "bf_por_voto": "Bolsa Família por Voto (R$)",
                    "pct_cand_1": f"% Votos {cand_1_nome.title()}",
                    "vencedor_municipio": "Vencedor",
                },
            )
            fig_bf.add_hline(y=50, line_dash="dash", line_color="gray")
            st.plotly_chart(fig_bf, use_container_width=True)

    with c_right:
        st.subheader("Indicadores Educacionais (IDEB) vs. Resultado")
        etapa_sel = st.selectbox(
            "Selecione a Etapa do IDEB",
            options=[
                ("ideb_ai_2025", "Anos Iniciais (2025)"),
                ("ideb_af_2025", "Anos Finais (2025)"),
                ("ideb_em_2025", "Ensino Médio (2025)"),
                ("delta_ideb_af", "Variação Anos Finais (2023–2025)"),
            ],
            format_func=lambda x: x[1],
        )
        col_ideb, label_ideb = etapa_sel
        df_scatter2 = df_filtrado.dropna(subset=[col_ideb, "pct_cand_1"])

        if len(df_scatter2) > 2:
            r_id, p_id = stats.pearsonr(df_scatter2[col_ideb], df_scatter2["pct_cand_1"])
            st.caption(f"Correlação de Pearson: **r = {r_id:.3f}** (p-valor = {p_id:.2e})")

            fig_ideb = px.scatter(
                df_scatter2,
                x=col_ideb,
                y="pct_cand_1",
                color="vencedor_municipio",
                hover_name="MUNICIPIO_LABEL",
                color_discrete_map={cand_1_nome: "#cb181d", cand_2_nome: "#238b45"},
                labels={
                    col_ideb: label_ideb,
                    "pct_cand_1": f"% Votos {cand_1_nome.title()}",
                    "vencedor_municipio": "Vencedor",
                },
            )
            fig_ideb.add_hline(y=50, line_dash="dash", line_color="gray")
            st.plotly_chart(fig_ideb, use_container_width=True)

with tab_modelo:
    st.subheader("Classificação de Vitória Municipal (Random Forest)")
    st.markdown(
        "Treinamento supervisionado para prever `vitoria_cand_1` a partir de variáveis socioeconômicas e educacionais."
    )

    features_candidatas = [
        "bf_por_voto",
        "valor_medio_bf",
        "pct_abstencao",
        "ideb_ai_2025",
        "ideb_af_2025",
        "ideb_em_2025",
        "delta_ideb_ai",
        "delta_ideb_af",
    ]
    features_disp = [f for f in features_candidatas if f in df_base.columns]
    features_sel = st.multiselect("Variáveis Preditoras (Features)", features_disp, default=features_disp[:5])

    if len(features_sel) >= 2:
        df_ml = df_base[features_sel + ["vitoria_cand_1"]].dropna()
        X = df_ml[features_sel]
        y = df_ml["vitoria_cand_1"]

        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)
        clf = RandomForestClassifier(n_estimators=200, random_state=42)
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)

        skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        cv_scores = cross_val_score(clf, X, y, cv=skf, scoring="f1_macro")

        f1_teste = f1_score(y_test, y_pred, average="macro", zero_division=0)

        m1, m2, m3 = st.columns(3)
        m1.metric("Amostras Válidas", len(df_ml))
        m2.metric("Macro-F1 (Teste 25%)", f"{f1_teste:.4f}")
        m3.metric("Macro-F1 CV (5-Fold)", f"{cv_scores.mean():.4f} ± {cv_scores.std():.4f}")

        c_imp, c_cm = st.columns(2)
        with c_imp:
            df_imp = pd.DataFrame({"Feature": features_sel, "Importância": clf.feature_importances_}).sort_values(
                "Importância", ascending=True
            )
            fig_imp = px.bar(df_imp, x="Importância", y="Feature", orientation="h", title="Importância das Variáveis")
            st.plotly_chart(fig_imp, use_container_width=True)

        with c_cm:
            cm = confusion_matrix(y_test, y_pred)
            fig_cm = px.imshow(
                cm,
                text_auto=True,
                x=[cand_2_nome.title(), cand_1_nome.title()],
                y=[cand_2_nome.title(), cand_1_nome.title()],
                labels=dict(x="Predito", y="Real", color="Qtd"),
                title="Matriz de Confusão",
                color_continuous_scale="Blues",
            )
            st.plotly_chart(fig_cm, use_container_width=True)
    else:
        st.info("Selecione pelo menos 2 variáveis preditoras.")

with tab_dados:
    st.subheader("Base Consolidada Filtrada")
    colunas_exibir = [
        "MUNICIPIO_LABEL",
        "vencedor_municipio",
        "pct_cand_1",
        "pct_cand_2",
        "total_votos_2cands",
        "pct_abstencao",
        "qtd_beneficiarios",
        "bf_por_voto",
        "ideb_ai_2025",
        "ideb_af_2025",
        "ideb_em_2025",
    ]
    colunas_validas = [c for c in colunas_exibir if c in df_filtrado.columns]
    st.dataframe(df_filtrado[colunas_validas], use_container_width=True)

    csv_export = df_filtrado[colunas_validas].to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="Baixar CSV Filtrado",
        data=csv_export,
        file_name="mg_2026_filtrado.csv",
        mime="text/csv",
    )