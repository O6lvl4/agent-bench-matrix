import os
import gradio as gr
import pandas as pd
import json
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from collections import Counter
from apscheduler.schedulers.background import BackgroundScheduler
import numpy as np

from scorer import question_scorer
from content import format_error, format_warning, format_log, TITLE, LINKS, INTRODUCTION_TEXT, LEADERBOARD_TEXT, CITATION_BUTTON_LABEL, EVALUATION_DETAILS, CITATION_BUTTON_TEXT, model_hyperlink, SUBMIT_INTRODUCTION

TOKEN = os.environ.get("TOKEN", None)

OWNER = "Online-Mind2Web"
YEAR_VERSION = "2025"
LOCAL_DEBUG = True

def _format_sr_column(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    out = numeric.map(lambda x: f"{x:.1f}" if pd.notna(x) else "")

    # Wherever coercion failed (original was str / NaN), restore original value
    mask = numeric.isna() & series.notna()
    out[mask] = series[mask]
    return out

def get_dataframe_from_results(eval_path):
    df = pd.read_csv(eval_path)

    if "Verified" not in df.columns:
        df = df.sort_values(by=["Average SR"], ascending=False)
    else:
        df = df.sort_values(
        by=["Verified", "Average SR"],
        ascending=[False, False],
        kind="mergesort"
    )
    
    for col in ['Easy', 'Medium', 'Hard', 'Average SR']:
        if col in df.columns:
            df[col] = _format_sr_column(df[col])
    return df

# Auto-eval judges (WebJudge backbones). Each judge has its own leaderboard CSV;
# success rates from different judges are NOT directly comparable.
DEFAULT_JUDGE = "o4-mini"
AUTO_EVAL_JUDGES = {
    "o4-mini": {
        "csv": "./auto_o4-mini_Mind2Web-Online - Leaderboard_data.csv",
    },
    "GPT-6 Luna": {
        "csv": "./auto_gpt6-luna_Mind2Web-Online - Leaderboard_data.csv",
    },
}

def load_auto_eval_dataframe(judge: str) -> pd.DataFrame:
    return get_dataframe_from_results(AUTO_EVAL_JUDGES[judge]["csv"])

def auto_eval_plot_title(judge: str) -> str:
    return f"Auto-eval success rate over time (WebJudge: {judge})"

auto_eval_dataframe_test = load_auto_eval_dataframe(DEFAULT_JUDGE)
human_eval_dataframe_test = get_dataframe_from_results('./human_Mind2Web-Online - Leaderboard_data.csv')
TYPES = ["markdown", "str", "markdown", "markdown", "number", "number", "number", "number", "str", "str", "markdown", "str"]

def df_to_gradio(df: pd.DataFrame) -> dict:
    display_df = df.drop(columns=["Release Time"], errors="ignore")
    headers = display_df.columns.tolist()
    data = display_df.values.tolist()
    # simple styling: red if not verified
    if "Verified" in display_df.columns:
        verified_idx = headers.index("Verified")
        styling = [["background-color:#ffcccc" if not row[verified_idx] else "" for _ in headers] for row in data]
    else:
        styling = [["" for _ in headers] for _ in data]
    return {"data": data, "headers": headers, "metadata": {"styling": styling}}

def gradio_plot_wrapper(json_file):
    return plot_heatmap_with_performance_bar(json_file.name)

def style_auto_df(df: pd.DataFrame):
    def _row_style(row):
        bg = "background-color: #ffcccc" if row["Verified"] != True else ""
        return [bg] * len(row)

    styler = df.style.apply(_row_style, axis=1)
    try:
        styler = styler.hide(axis="index")
    except Exception:
        pass
    return styler

def nice_bounds(low: float, high: float) -> tuple[float, float]:
    if low == high:
        low -= 1; high += 1
    return (np.floor(low / 10) * 10, np.ceil(high / 10) * 10)

def extract_agent_name(agent_str: str) -> str:
    """Extract agent name from markdown link format [Name](url) or plain text"""
    import re
    match = re.match(r'\[([^\]]+)\]', agent_str)
    if match:
        return match.group(1)
    return agent_str

def plot_sr_vs_time(df: pd.DataFrame, title: str = "Success rate over time", fixed_y_max: float | None = None) -> go.Figure:

    work = df.copy()
    if "Verified" in work.columns:
        work = work[work["Verified"] == True].copy()  # filter out unverified rows

    time_col = "Release Time" if "Release Time" in work.columns else "Date"
    work["Release Time"] = pd.to_datetime(work[time_col], errors="coerce")
    work["Average SR"] = pd.to_numeric(work["Average SR"], errors="coerce")
    work = work.dropna(subset=["Release Time", "Average SR"])

    agents = work["Agent"].unique().tolist()
    color_map = {a: f"hsl({int(360*i/len(agents))},70%,45%)" for i, a in enumerate(agents)}

    fig = go.Figure()

    y_min_raw, y_max_raw = work["Average SR"].min(), work["Average SR"].max()
    y_min, y_max = nice_bounds(y_min_raw, y_max_raw)
    if fixed_y_max is not None:
        y_max = fixed_y_max
    band_edges = np.linspace(y_min, y_max, 4)
    band_cols = ["rgba(226,247,226,0.35)", "rgba(255,255,204,0.35)", "rgba(255,228,225,0.35)"]
    shapes = [
        dict(type="rect", xref="paper", yref="y", x0=0, x1=1, y0=band_edges[i], y1=band_edges[i+1],
             fillcolor=band_cols[i], line_width=0)
        for i in range(3)
    ]

    for _, row in work.iterrows():
        agent_display_name = extract_agent_name(row["Agent"])
        fig.add_trace(
            go.Scatter(
                x=[row["Release Time"]],
                y=[row["Average SR"]],
                mode="markers",
                customdata=[[agent_display_name]],
                marker=dict(size=10, color=color_map[row["Agent"]], opacity=0.9),
                hovertemplate="Agent: %{customdata[0]}<br>SR: %{y:.1f}%<br>Date: %{x|%Y-%m}<extra></extra>",
                showlegend=False,
            )
        )

    # Place agent name labels, spreading apart any that would overlap.
    y_cluster_thresh = 6.0   # points closer than this (in SR units) on the same date form a cluster
    label_gap = 5.0          # vertical spacing between spread-out labels (SR units)
    label_dx = pd.Timedelta(days=8)
    annotations = []
    for _, grp in work.groupby("Release Time"):
        rows = grp.sort_values("Average SR").to_dict("records")
        subclusters = [[rows[0]]]
        for r in rows[1:]:
            if r["Average SR"] - subclusters[-1][-1]["Average SR"] < y_cluster_thresh:
                subclusters[-1].append(r)
            else:
                subclusters.append([r])

        for sc in subclusters:
            if len(sc) == 1:
                r = sc[0]
                annotations.append(dict(
                    x=r["Release Time"], y=r["Average SR"],
                    text=extract_agent_name(r["Agent"]),
                    showarrow=False, yshift=14,
                    font=dict(size=11), xanchor="center", yanchor="bottom",
                ))
            else:
                n = len(sc)
                center = sum(r["Average SR"] for r in sc) / n
                start = center - label_gap * (n - 1) / 2
                for i, r in enumerate(sc):
                    annotations.append(dict(
                        x=r["Release Time"], y=r["Average SR"],
                        ax=r["Release Time"] + label_dx, ay=start + i * label_gap,
                        axref="x", ayref="y",
                        text=extract_agent_name(r["Agent"]),
                        showarrow=True, arrowhead=0, arrowwidth=1,
                        arrowcolor="rgba(0,0,0,0.3)",
                        font=dict(size=11), xanchor="left", yanchor="middle",
                    ))

    if len(work) >= 2:
        # Fit the trend on the SOTA frontier (best score achieved so far) instead of
        # every point, so the line reflects steady progress at the capability frontier
        # rather than being skewed by weaker / outlier models.
        frontier = work.sort_values("Release Time", kind="mergesort")
        on_frontier = frontier["Average SR"] >= frontier["Average SR"].cummax()
        frontier = frontier[on_frontier]
        fit_df = frontier if len(frontier) >= 2 else work
        x_numeric = fit_df["Release Time"].map(pd.Timestamp.toordinal)
        slope, intercept = np.polyfit(x_numeric, fit_df["Average SR"], 1)
        x_range = pd.to_datetime([work["Release Time"].min(), work["Release Time"].max()])
        y_pred = slope * x_range.map(pd.Timestamp.toordinal) + intercept
        fig.add_trace(go.Scatter(x=x_range, y=y_pred, mode="lines", line=dict(color="rgba(0,0,0,0.6)", dash="dash"), name="Frontier trend", hoverinfo="skip"))
    
    fig.update_layout(
                    title=dict(text=title, x=0.5, xanchor="center", font=dict(size=22)),
                    xaxis_title="Release Time",
                    yaxis_title="Success Rate",
                    template="plotly_white",
                    autosize=True,
                    height=700,
                    shapes=shapes,
                    annotations=annotations
                    )
    x_min = work["Release Time"].min() - pd.Timedelta(days=20)
    x_max = work["Release Time"].max() + pd.Timedelta(days=55)
    fig.update_xaxes(range=[x_min, x_max], dtick="M3", tickformat="%Y-%m", showspikes=True, spikemode="across", spikecolor="rgba(0,0,0,0.4)", spikethickness=1, spikedash="dot")
    fig.update_yaxes(range=[y_min, y_max], showspikes=True, spikemode="across", spikecolor="rgba(0,0,0,0.4)", spikethickness=1, spikedash="dot")
    return fig

def plot_heatmap_with_performance_bar(json_file):
    with open(json_file, "r") as f:
        data = json.load(f)

    agents = [k for k in data[0].keys() if k.endswith("_human_label")]
    records = []
    original_ids = [task["task_id"] for task in data]

    for task in data:
        task_id = task["task_id"]
        for agent in agents:
            raw_val = task.get(agent, "0")
            try:
                val = int(raw_val)
            except ValueError:
                val = 0
            val = 1 if val == 1 else 0
            records.append({
                "Task ID": task_id,
                "Agent": agent.replace("_human_label", ""),
                "Success": val
            })

    df = pd.DataFrame(records)
    pivot = df.pivot_table(index="Agent", columns="Task ID", values="Success", aggfunc="max")

    for task_id in original_ids:
        if task_id not in pivot.columns:
            pivot[task_id] = 0
    pivot = pivot[original_ids]

    agent_success_rate = pivot.sum(axis=1) / pivot.shape[1]
    pivot["SuccessRate"] = agent_success_rate
    pivot = pivot.sort_values(by="SuccessRate", ascending=False)
    pivot = pivot.drop(columns=["SuccessRate"])

    agent_name_map = {
    "Operator": "Operator",
    "Agent-E": "Agent-E",
    "Browser_Use": "Browser Use",
    "Claude_Computer_Use": "Claude Computer Use",
    "SeeAct": "SeeAct"
    }
    sorted_agents = pivot.index.tolist()
    pivot.index = [
        f"{agent_name_map.get(agent, agent)} ({agent_success_rate[agent]*100:.1f}%)"
        for agent in sorted_agents
    ]

    custom_labels = [["Success" if val == 1 else "Failure" for val in row] for row in pivot.values]
    any_agent_solved = pivot.max(axis=0).sum()
    best_agent_solved = pivot.sum(axis=1).max()
    total_tasks = len(original_ids)

    fig = make_subplots(
        rows=2, cols=1,
        row_heights=[0.8, 0.2],
        vertical_spacing=0.08,
        subplot_titles=("TASK ID", ""),
        shared_xaxes=False
    )

    fig.add_trace(go.Heatmap(
        z=pivot.values,
        x=pivot.columns,
        y=pivot.index,
        colorscale=[[0, "white"], [1, "skyblue"]],
        zmin=0,
        zmax=1,
        showscale=False,
        customdata=custom_labels,
        hovertemplate="Agent: %{y}<br>Task ID: %{x}<br>Completion: %{customdata}<extra></extra>"
    ), row=1, col=1)

    fig.add_trace(go.Bar(
        y=["Any agent", "Best agent"],
        x=[any_agent_solved, best_agent_solved],
        orientation='h',
        marker_color=["dodgerblue", "mediumseagreen"],
        text=[
            f"{int(any_agent_solved)}/{total_tasks} ({any_agent_solved / total_tasks:.1%})",
            f"{int(best_agent_solved)}/{total_tasks} ({best_agent_solved / total_tasks:.1%})"
        ],
        textposition="auto",
        showlegend=False
    ), row=2, col=1)

    fig.add_trace(go.Scatter(
        x=[None], y=[None],
        mode='markers',
        marker=dict(size=10, color='skyblue'),
        name='Success'
    ))
    fig.add_trace(go.Scatter(
        x=[None], y=[None],
        mode='markers',
        marker=dict(size=10, color='white', line=dict(width=1, color='black')),
        name='Failure'
    ))

    fig.update_xaxes(range=[0, total_tasks], row=2, col=1)
    fig.update_layout(
        height=600,
        xaxis=dict(showticklabels=False),
        yaxis=dict(title="Agent"),
        yaxis2=dict(title=""),
        margin=dict(t=60)
    )
    return fig

def switch_judge(judge: str):
    df = load_auto_eval_dataframe(judge)
    return (
        plot_sr_vs_time(df, title=auto_eval_plot_title(judge)),
        gr.Dataframe(value=df_to_gradio(df), datatype=TYPES, interactive=False, wrap=False, elem_id="auto-leaderboard-table"),
    )

def refresh(judge: str):
    sr_time_plot, auto_eval_dataframe_test = switch_judge(judge)
    human_eval_dataframe_test = get_dataframe_from_results('./human_Mind2Web-Online - Leaderboard_data.csv')
    human_sr_time_plot = plot_sr_vs_time(human_eval_dataframe_test, title="Human evaluation success rate over time", fixed_y_max=100)

    return auto_eval_dataframe_test, human_eval_dataframe_test, sr_time_plot, human_sr_time_plot


demo = gr.Blocks(css="""
#human-leaderboard-table { width: auto; min-width: calc(100% + 20px); }
#auto-leaderboard-table td:last-child,
#auto-leaderboard-table th:last-child {
    white-space: normal !important;
    min-width: 240px;
    max-width: 320px;
    vertical-align: top;
}
""")

with demo:
    gr.HTML(TITLE)
    gr.HTML(LINKS)
    gr.Markdown(INTRODUCTION_TEXT, elem_classes="markdown-text")

    with gr.Row():
        with gr.Accordion("📙 Citation", open=False):
            citation_button = gr.Textbox(
                value=CITATION_BUTTON_TEXT,
                label=CITATION_BUTTON_LABEL,
                elem_id="citation-button",
                lines=10,
            ) 

    gr.Markdown(LEADERBOARD_TEXT, elem_classes="markdown-text")

    with gr.Tab("Human Evaluation", elem_id="human-tab", id=1):
        # gr.Markdown("*Verified by Online-Mind2Web Team. Human evaluation results not listed on this leaderboard have not been reviewed or verified by our team, and we do not guarantee their accuracy.*")
        gr.HTML("""
<div style="background-color: #fff3cd; border-left: 4px solid #ffc107; padding: 10px 16px; border-radius: 4px; margin-bottom: 12px;">
    <span style="font-weight: 600; color: #856404;">Verified by Online-Mind2Web Team.</span>
    <br>
    <span style="color: #856404;">⚠️ Results not listed on this leaderboard have not been verified by Online Mind2Web Team, and their accuracy is not guaranteed.</span>
</div>
""")
        human_leaderboard_table_test = gr.Dataframe(
            value=human_eval_dataframe_test,
            datatype=TYPES,
            interactive=False,
            wrap=False
        )
        gr.Markdown("### Visualization")
        gr.Markdown("This figure shows the human-evaluated success rate of each agent over time. Each point represents an agent's average success rate at its release date, and the dashed line indicates the overall trend.")
        human_sr_time_plot = gr.Plot(plot_sr_vs_time(human_eval_dataframe_test, title="Human evaluation success rate over time", fixed_y_max=100))
        gr.Markdown(EVALUATION_DETAILS)

    with gr.Tab("Auto Evaluation", elem_id="auto-tab", id=2) as auto_tab:
        judge_radio = gr.Radio(
            choices=list(AUTO_EVAL_JUDGES.keys()),
            value=DEFAULT_JUDGE,
            label="Auto-eval judge (WebJudge backbone)",
            elem_id="judge-radio",
        )
        sr_time_plot = gr.Plot(plot_sr_vs_time(auto_eval_dataframe_test, title=auto_eval_plot_title(DEFAULT_JUDGE)))
        gr.Markdown('### Agents highlighted in red represent unverified results that may involve unreliable evaluations and are provided for reference only. You can refer to the "Note" column for more details.')
        auto_leaderboard_table_test = gr.Dataframe(value=df_to_gradio(auto_eval_dataframe_test), datatype=TYPES, interactive=False, wrap=False, elem_id="auto-leaderboard-table")
        judge_radio.change(
            switch_judge,
            inputs=[judge_radio],
            outputs=[sr_time_plot, auto_leaderboard_table_test],
        )
        # The plot is first rendered while this tab is hidden, so Plotly's autosize
        # measures a zero-width container and draws it at the wrong size. Re-render
        # it whenever the tab is opened so it is sized against the visible layout.
        auto_tab.select(
            lambda judge: plot_sr_vs_time(load_auto_eval_dataframe(judge), title=auto_eval_plot_title(judge)),
            inputs=[judge_radio],
            outputs=[sr_time_plot],
        )


    with gr.Tab("Submission Guideline", elem_id="submit-tab", id=3):
        with gr.Row():
            gr.Markdown(SUBMIT_INTRODUCTION, elem_classes="markdown-text")

    refresh_button = gr.Button("Refresh")
    refresh_button.click(
        refresh,
        inputs=[judge_radio],
        outputs=[
            auto_leaderboard_table_test,
            human_leaderboard_table_test,
            sr_time_plot,
            human_sr_time_plot
        ],
    )

    # When embedded in the Hugging Face Spaces page, Gradio's shell hardcodes the
    # iframe-resizer with `autoResize: false`, so the outer iframe's height is
    # measured only once at load -- before the async-rendered Dataframe/Plot
    # components expand -- and never updated again. The result is a frozen, too-short
    # iframe that clips the leaderboard tables/plots and can't be scrolled to
    # (zooming the page "fixes" it only because that forces a one-off re-measure).
    # Re-enable the library's continuous height syncing so the iframe keeps up with
    # async renders, tab switches, and the Refresh button. No-op outside an iframe.
    demo.load(
        None,
        None,
        None,
        js="""
() => {
    let tries = 0;
    const iv = setInterval(() => {
        if (window.parentIFrame && typeof window.parentIFrame.autoResize === "function") {
            window.parentIFrame.autoResize(true);
            window.parentIFrame.size();
            clearInterval(iv);
        } else if (++tries > 100) {
            clearInterval(iv);
        }
    }, 100);
}
""",
    )



scheduler = BackgroundScheduler()
scheduler.start()

if __name__ == "__main__":
    demo.launch(debug=True,share=True)
