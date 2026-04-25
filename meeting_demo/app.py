import streamlit as st
from groq import Groq
from tinydb import TinyDB, where
import datetime
import json
import pandas as pd

client = Groq(api_key=st.secrets["GROQ_API_KEY"])
db = TinyDB('history.json')

def analyze(text):
    prompt = f"""
你是一个专业的会议纪要结构化助手。

请对以下会议内容进行分析，输出严格JSON（不要markdown，不要解释）：

要求：
1. 自动去重（相同任务合并）
2. 处理口语、重复、打断等脏数据
3. 自动补全缺失字段（没有写"待定"）
4. 自动判断优先级（高/中/低）
5. 每个任务生成唯一id（格式：task_1, task_2...）
6. risks包含描述和负责人

输出格式：
{{
  "summary": "",
  "tasks": [
    {{
      "id": "task_1",
      "task": "",
      "owner": "",
      "deadline": "",
      "priority": ""
    }}
  ],
  "decisions": [],
  "risks": [
    {{
      "risk": "",
      "owner": ""
    }}
  ],
  "next_topics": []
}}

会议内容：
{text}
"""
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}]
    )
    content = response.choices[0].message.content
    try:
        content = content.strip().strip("```json").strip("```").strip()
        return json.loads(content)
    except:
        return {"error": content}

def refine(original_result, instruction):
    prompt = f"""
以下是一个JSON格式的会议纪要：

{json.dumps(original_result, ensure_ascii=False)}

请根据修改指令更新，只修改相关字段：

{instruction}

输出完整JSON（不要解释，不要markdown）
"""
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}]
    )
    content = response.choices[0].message.content
    try:
        content = content.strip().strip("```json").strip("```").strip()
        return json.loads(content)
    except:
        return original_result

def show_result(data, export_key):
    st.subheader("📌 总结")
    st.write(data.get("summary", ""))

    st.subheader("📋 任务")
    tasks = data.get("tasks", [])
    if tasks:
        df = pd.DataFrame(tasks)
        for col in ["id", "task", "owner", "deadline", "priority"]:
            if col not in df.columns:
                df[col] = "待定"
        df = df[["id", "task", "owner", "deadline", "priority"]]
        df.columns = ["ID", "任务", "负责人", "截止时间", "优先级"]
        st.dataframe(df, use_container_width=True)
        csv = df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("导出任务CSV", csv,
                          file_name="任务列表.csv",
                          mime="text/csv",
                          key=f"csv_{export_key}")
    else:
        st.write("无")

    st.subheader("✅ 决策")
    decisions = data.get("decisions", [])
    if decisions:
        for d in decisions:
            st.write(f"- {d}")
    else:
        st.write("无")

    st.subheader("⚠️ 风险")
    risks = data.get("risks", [])
    if risks:
        df_risks = pd.DataFrame(risks)
        if "risk" in df_risks.columns and "owner" in df_risks.columns:
            df_risks.columns = ["风险描述", "负责人"]
        st.dataframe(df_risks, use_container_width=True)
    else:
        st.write("无")

    st.subheader("📅 下次议题")
    topics = data.get("next_topics", [])
    if topics:
        for t in topics:
            st.write(f"- {t}")
    else:
        st.write("无")

    export_str = json.dumps(data, ensure_ascii=False, indent=2)
    st.download_button("导出JSON", export_str,
                      file_name="会议纪要.json",
                      mime="application/json",
                      key=export_key)

st.set_page_config(page_title="会议纪要AI工具", layout="wide")
tab1, tab2, tab3 = st.tabs(["单条处理", "批量处理", "历史记录"])

with tab1:
    st.header("单条处理")
    text = st.text_area("输入会议记录", height=200,
                        placeholder="粘贴会议记录原文，支持口语化、逻辑跳跃的真实录音转写")

    if st.button("开始分析", type="primary"):
        if not text.strip():
            st.warning("请先输入会议记录")
        else:
            with st.spinner("AI处理中..."):
                result = analyze(text)
                record_id = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
                db.insert({
                    "id": record_id,
                    "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "input": text[:100] + "...",
                    "result": result
                })
                st.session_state["tab1_result"] = result
                st.success("完成，已保存到历史记录")

    if "tab1_result" in st.session_state:
        data = st.session_state["tab1_result"]
        if "error" not in data:
            show_result(data, "export_tab1")
        else:
            st.error("AI返回格式有误")
            st.code(data["error"])

with tab2:
    st.header("批量处理")

    if "batch_count" not in st.session_state:
        st.session_state["batch_count"] = 2

    col1, col2 = st.columns([1, 5])
    with col1:
        if st.button("+ 添加一段"):
            st.session_state["batch_count"] += 1
            st.rerun()
    with col2:
        if st.session_state["batch_count"] > 1:
            if st.button("- 删除最后一段"):
                st.session_state["batch_count"] -= 1
                st.rerun()

    inputs = []
    for i in range(st.session_state["batch_count"]):
        t = st.text_area(f"第 {i+1} 段", height=150, key=f"batch_{i}",
                         placeholder=f"粘贴第 {i+1} 段会议记录")
        inputs.append(t)

    if st.button("批量开始", type="primary"):
        segments = [s.strip() for s in inputs if s.strip()]
        if not segments:
            st.warning("请至少填写一段")
        else:
            progress = st.progress(0)
            batch_results = []
            for i, seg in enumerate(segments):
                with st.spinner(f"处理第 {i+1}/{len(segments)} 段..."):
                    r = analyze(seg)
                    batch_results.append(r)
                    db.insert({
                        "id": datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"),
                        "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "input": seg[:100] + "...",
                        "result": r
                    })
                progress.progress((i+1)/len(segments))
            st.session_state["batch_results"] = batch_results
            st.success(f"完成！共处理 {len(segments)} 段，已保存到历史记录")

    if "batch_results" in st.session_state:
        for i, r in enumerate(st.session_state["batch_results"]):
            st.markdown(f"### 第 {i+1} 段")
            if "error" not in r:
                show_result(r, f"export_batch_{i}")
            st.markdown("---")

with tab3:
    st.header("历史记录")
    records = db.all()
    if not records:
        st.info("暂无历史记录")
    else:
        st.caption(f"共 {len(records)} 条记录")
        for i, rec in enumerate(reversed(records)):
            with st.expander(f"🕐 {rec['time']}　　{rec['input']}"):
                key = f"res_{rec['id']}"
                if key not in st.session_state:
                    st.session_state[key] = rec["result"]

                data = st.session_state[key]
                if "error" not in data:
                    show_result(data, f"export_hist_{i}")
                else:
                    st.error("格式有误")
                    st.code(data["error"])

                st.markdown("---")
                instruction = st.text_input("修改指令",
                                           placeholder="例如：把Bob的截止时间改成下周一",
                                           key=f"inst_{i}")
                if st.button("执行修改", key=f"btn_{i}"):
                    if instruction.strip():
                        with st.spinner("修改中..."):
                            updated = refine(data, instruction)
                            st.session_state[key] = updated
                            db.update({"result": updated}, where("id") == rec["id"])
                            st.rerun()

        st.markdown("---")
        if st.button("清空全部历史"):
            db.truncate()
            st.session_state.clear()
            st.success("已清空")
            st.rerun()