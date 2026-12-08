import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from src.graph import app  # noqa: E402

st.set_page_config(page_title="Job App Agent", page_icon="🎯", layout="wide")

st.title("🎯 Job Application Agent")
st.caption("Paste a job URL + your resume → get a fit score, gap analysis, and tailored cover letter in seconds.")

col1, col2 = st.columns(2)

with col1:
    st.subheader("Job Description")
    job_input = st.text_area(
        "Paste a job URL or the full job description text",
        height=250,
        placeholder="https://example.com/jobs/ml-engineer or paste the JD text...",
    )

with col2:
    st.subheader("Your Resume")
    resume_input = st.text_area(
        "Paste your resume text",
        height=250,
        placeholder="Paste your resume content here...",
    )

if st.button("🚀 Analyze & Generate", type="primary", use_container_width=True):
    if not job_input or not resume_input:
        st.error("Please provide both a job description and your resume.")
    else:
        with st.status("Running agent pipeline...", expanded=True) as status:
            st.write("🔍 Parsing job description...")
            result = app.invoke({
                "job_url": job_input,
                "resume_text": resume_input,
            })
            status.update(label="Complete!", state="complete")

        tab1, tab2, tab3 = st.tabs(["📊 Fit Score & Match", "🔎 Gap Analysis", "✉️ Cover Letter"])

        with tab1:
            score = result.get("fit_score", 0)
            st.metric("Fit Score", f"{score:.0f}%")

            col_m, col_g = st.columns(2)
            with col_m:
                st.markdown("**✅ Matched Skills**")
                for s in result.get("matched_skills", []):
                    st.markdown(f"- {s}")
            with col_g:
                st.markdown("**❌ Missing Skills**")
                for s in result.get("missing_skills", []):
                    st.markdown(f"- {s}")

        with tab2:
            st.markdown(result.get("gap_analysis", "No analysis available."))

        with tab3:
            cover_letter = result.get("cover_letter", "")
            st.markdown(cover_letter)
            st.download_button(
                "📥 Download Cover Letter",
                cover_letter,
                file_name="cover_letter.txt",
                mime="text/plain",
            )
