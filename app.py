import os
import re
import json
import time
import tempfile
import streamlit as st
from github import Github, GithubException
from google import genai
from google.genai import types

st.set_page_config(
    page_title="시공기술사 노트 아카이브",
    layout="wide",
    initial_sidebar_state="auto"
)

# ---------------- 모던 & 미니멀 커스텀 CSS ----------------
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 2.2rem;
        padding-bottom: 3rem;
        max-width: 1280px;
    }

    h1 {
        font-weight: 700 !important;
        letter-spacing: -0.03em !important;
        font-size: 1.85rem !important;
        color: #111827 !important;
        margin-bottom: 0.25rem !important;
    }
    h2, h3, h4 {
        font-weight: 600 !important;
        letter-spacing: -0.02em !important;
        color: #1f2937 !important;
    }

    .app-subtitle {
        color: #6b7280;
        font-size: 0.92rem;
        margin-bottom: 1.6rem;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 1.5rem;
        border-bottom: 1px solid #e5e7eb;
        margin-bottom: 1.25rem;
    }
    .stTabs [data-baseweb="tab"] {
        font-size: 0.95rem;
        font-weight: 500;
        color: #6b7280;
        padding: 0.6rem 0.2rem;
        border-bottom: 2px solid transparent;
    }
    .stTabs [aria-selected="true"] {
        color: #111827 !important;
        font-weight: 600 !important;
        border-bottom: 2px solid #111827 !important;
    }

    /* 파일 업로드(드래그 앤 드롭) 영역 확대 & 모던화 */
    [data-testid="stFileUploaderDropzone"] {
        min-height: 240px;
        padding: 40px 24px;
        border: 1.5px dashed #cbd5e1;
        border-radius: 12px;
        background-color: #f8fafc;
        transition: all 0.15s ease;
    }
    [data-testid="stFileUploaderDropzone"]:hover {
        background-color: #f1f5f9;
        border-color: #334155;
    }

    /* 업로드된 파일 목록 5줄 이상 한눈에 보이도록 확대 */
    [data-testid="stFileUploader"] section + div {
        max-height: 320px !important;
        overflow-y: auto !important;
    }
    [data-testid="stFileUploader"] ul {
        max-height: 320px !important;
        overflow-y: auto !important;
    }

    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 500;
        font-size: 0.88rem;
        border: 1px solid #e5e7eb;
        transition: all 0.15s ease;
    }
    .stButton > button[kind="primary"] {
        background-color: #111827;
        border-color: #111827;
        color: #ffffff;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #374151;
        border-color: #374151;
    }
    .stButton > button[kind="secondary"] {
        background-color: #ffffff;
        color: #374151;
    }
    .stButton > button[kind="secondary"]:hover {
        background-color: #f9fafb;
        border-color: #9ca3af;
        color: #111827;
    }

    .sidebar-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #6b7280;
        margin-bottom: 0.6rem;
    }

    .svg-card {
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 10px;
        padding: 18px;
        margin: 14px 0;
        text-align: center;
        overflow-x: auto;
    }
    </style>
    """,
    unsafe_allow_html=True
)

st.markdown("# 시공기술사 마스터 노트")
st.markdown('<div class="app-subtitle">서브노트 자동 분류 · 핵심/차별화 병합 · 영구 아카이브</div>', unsafe_allow_html=True)

# ---------------- 사이드바 로그인 ----------------
with st.sidebar:
    st.markdown('<div class="sidebar-label">Access</div>', unsafe_allow_html=True)
    user_pw = st.text_input("비밀번호", type="password", placeholder="비밀번호 입력", label_visibility="collapsed")
    st.markdown("---")
    st.markdown(
        "**사용 안내**\n"
        "- **자료 업로드:** PDF/이미지 분석 후 공종별 노트에 누적 병합\n"
        "- **노트 보관함:** 키워드 검색 및 좌측 목록 선택 후 열람·편집"
    )

correct_pw = st.secrets.get("APP_PASSWORD", "")
if not correct_pw or user_pw != correct_pw:
    st.info("좌측 사이드바에 비밀번호를 입력해 주세요.")
    st.stop()

# API 및 GitHub 연결
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
gh = Github(st.secrets["GITHUB_TOKEN"])
repo = gh.get_repo(st.secrets["GITHUB_REPO"])
NOTES_FOLDER = "master_notes"

# ---------------- 헬퍼 함수 ----------------
def call_gemini_with_retry(contents, config, model="gemini-3.5-flash-lite", max_retries=4):
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config
            )
        except Exception as e:
            err_msg = str(e)
            if any(code in err_msg for code in ["503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED"]):
                wait_sec = 6 * (attempt + 1)
                if attempt < max_retries - 1:
                    st.toast(f"서버 혼잡으로 {wait_sec}초 후 재시도합니다 ({attempt+1}/{max_retries})")
                    time.sleep(wait_sec)
                    continue
            raise e

def upload_to_gemini(uploaded_file):
    suffix = os.path.splitext(uploaded_file.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        tmp_path = tmp.name
    try:
        return client.files.upload(file=tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

def analyze_and_classify(gemini_file, filename: str) -> dict:
    prompt = """
    이 자료(시공기술사 서브노트 PDF/이미지)를 분석하여 반드시 아래 JSON 형식으로만 응답하세요.
    {
      "category": "대분류 공종 (예: 토공사, 기초공사, 철근콘크리트공사, 철골공사, 방수공사, 마감공사, 가설공정품질 중 택1)",
      "sub_topic": "세부 핵심 주제명",
      "key_points": "자료 내 핵심 키워드, 수치, 기준(KCS), 원인, 대책, 도식 내용을 명사형·개조식으로 상세 추출"
    }
    """
    response = call_gemini_with_retry(
        contents=[gemini_file, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1
        )
    )
    result = json.loads(response.text)
    if isinstance(result, list):
        result = result[0] if len(result) > 0 else {}
    result["filename"] = filename
    return result

def get_existing_note(category: str):
    safe_name = category.replace("/", "_").replace(" ", "")
    path = f"{NOTES_FOLDER}/{safe_name}.md"
    try:
        file_content = repo.get_contents(path)
        return file_content.decoded_content.decode("utf-8"), file_content.sha, path
    except GithubException:
        return "", None, path

def save_note_to_github(path: str, content: str, sha: str = None, message: str = "Update master note"):
    if sha:
        repo.update_file(path, message, content, sha)
    else:
        repo.create_file(path, message, content)

def delete_note_from_github(path: str, sha: str, message: str = "Delete master note"):
    repo.delete_file(path, message, sha)

def list_saved_notes():
    try:
        contents = repo.get_contents(NOTES_FOLDER)
        return sorted([c for c in contents if c.name.endswith(".md")], key=lambda x: x.name)
    except GithubException:
        return []

def synthesize_and_merge_note(category: str, existing_md: str, items: list) -> str:
    new_text = ""
    for i, item in enumerate(items, 1):
