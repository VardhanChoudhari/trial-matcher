# app/ui.py
import os
import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Clinical Trial Matcher")
st.title("Clinical Trial Matcher")
st.caption("Decision support only, not medical advice.")

desc = st.text_area("Describe the patient",
                    "45 year old woman with type 2 diabetes on metformin, no kidney problems")
col1, col2, col3 = st.columns(3)
age = col1.number_input("Age", 0, 120, 45)
sex = col2.selectbox("Sex", ["FEMALE", "MALE"])
country = col3.text_input("Country (optional)")

if st.button("Find trials"):
    with st.spinner("Searching and checking eligibility (about a minute)..."):
        r = requests.post(f"{API_URL}/match", timeout=600,
                          json={"description": desc, "age": int(age), "sex": sex,
                                "country": country or None})
    if r.status_code != 200:
        st.error(f"Error {r.status_code}: {r.text[:300]}")
    else:
        data = r.json()
        st.write(f"Checked {data['checked']} trials, {len(data['results'])} not rejected.")
        for t in data["results"]:
            with st.expander(f"[{t['verdict']}] {t['nct_id']}: {t['title']}"):
                st.write(t["explanation"])
                for ev in t["evidence"]:
                    tag = "verified" if ev.get("verified") else "UNVERIFIED"
                    st.markdown(f"- *{ev.get('effect')}* ({tag}): {ev.get('quote')}")
                st.markdown(f"[Open on ClinicalTrials.gov](https://clinicaltrials.gov/study/{t['nct_id']})")