import os
import json
import time
import tempfile
import streamlit as st
from github import Github, GithubException
from google import genai
from google.genai import types

st.set_page_config(page_title="시공기술사 마스터 노트 누적 시스템", layout="wide")
st.title("🏗️ 시공기술사 마스터 노트 자동 누적 & 보관함")

# ---------------- 사이드바 로그인 ----------------
with st.sidebar:
    st.header("로그인")
    user_pw = st.text_input("비밀번호 입력", type="password")
    st.markdown("---")
    st.markdown("**기능 안내**\n- **탭1:** 자료 업로드 → 기존 노트에 자동 누적 병합\n- **탭2:** 공종별 폴더(GitHub) 열람·직접 편집·다운로드")

correct_pw = st.secrets.get("APP_PASSWORD", "")
if not correct_pw or user_pw != correct_pw:
    st.info("좌측 사이드바에 비밀번호를 입력하세요.")
    st.stop()

# API 및 GitHub 연결
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
gh = Github(st.secrets["GITHUB_TOKEN"])
repo = gh.get_repo(st.secrets["GITHUB_REPO"])
NOTES_FOLDER = "master_notes"

# ---------------- 헬퍼 함수 (503/429 자동 재시도 포함) ----------------
def call_gemini_with_retry(contents, config, model="gemini-3.5-flash-lite", max_retries=4):
    """503(서버 혼잡) 또는 429(요청 제한) 오류 발생 시 자동으로 대기 후 재시도"""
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
                    st.toast(f"⏳ AI 서버 일시 혼잡({wait_sec}초 대기 후 자동 재시도 {attempt+1}/{max_retries})")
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
    """GitHub master_notes 폴더에서 기존 마스터 노트 불러오기"""
    safe_name = category.replace("/", "_").replace(" ", "")
    path = f"{NOTES_FOLDER}/{safe_name}.md"
    try:
        file_content = repo.get_contents(path)
        return file_content.decoded_content.decode("utf-8"), file_content.sha, path
    except GithubException:
        return "", None, path

def save_note_to_github(path: str, content: str, sha: str = None, message: str = "Update master note"):
    """GitHub master_notes 폴더에 생성 또는 덮어쓰기 저장"""
    if sha:
        repo.update_file(path, message, content, sha)
    else:
        repo.create_file(path, message, content)

def delete_note_from_github(path: str, sha: str, message: str = "Delete master note"):
    """GitHub master_notes 폴더에서 지정된 .md 파일 삭제"""
    repo.delete_file(path, message, sha)
    
def list_saved_notes():
    """GitHub master_notes 폴더 내 저장된 .md 파일 목록 반환"""
    try:
        contents = repo.get_contents(NOTES_FOLDER)
        return [c for c in contents if c.name.endswith(".md")]
    except GithubException:
        return []

def synthesize_and_merge_note(category: str, existing_md: str, items: list) -> str:
    new_text = ""
    for i, item in enumerate(items, 1):
        new_text += f"\n### [신규 자료 {i}: {item['filename']} | 세부주제: {item['sub_topic']}]\n{item['key_points']}\n"

    system_instruction = """
    당신은 건축시공기술사 수석 합격자이자 채점위원 수준의 멘토입니다.
    [기존 마스터 노트]가 있다면 절대로 핵심 내용을 삭제하지 말고, [신규 추가 자료]를 교차 분석해 통합·업그레이드하세요.

    [작성 원칙]
    1. 문체: 서술형 금지. 명사형 종결, 개조식, 핵심 키워드·수치 중심 압축.
    2. 융합 전략:
       - [★ 빈출·공통 핵심]: 여러 자료에서 반복 등장하는 필수 이론, 메커니즘, 원인/대책.
       - [💡 차별화 Kick]: 소수 자료에만 있으나 고득점을 가르는 최신 기준(KCS), 특수 수치, 현장 사례.
    3. 구조: 기술사 표준 목차 준수 (개요 → 분류/원리/메커니즘 → 문제점/원인 → 대책/시공 유의사항 → 결론/현장 제언).
    4. 시각화 (절대 ASCII 아트 및 코드블록 금지):
       - 텍스트 기호(|, ─, ┌ 등)를 절대 사용하지 마세요.
       - 반드시 순수 SVG 태그(<svg> ... </svg>)만 본문에 직접 작성하세요.
       - 중요 규칙:
         * ```svg 또는 ``` 같은 마크다운 코드 블록 기호를 절대 감싸지 마세요.
         * <svg>와 </svg> 태그 내부에는 빈 줄(엔터 두 번)을 절대 넣지 마세요.
         * viewBox="0 0 700 320" 기준, width="100%", 흰 배경(<rect width="100%" height="100%" fill="#ffffff"/>).
         * 미니멀 컬러: 검은색(#222222) 실선, 연한 회색(#f0f2f5) 채움, 포인트 블루(#1d6fa5) 치수선.
    """

    if existing_md:
        prompt = f"[카테고리]: {category}\n\n[기존 마스터 노트]\n{existing_md}\n\n[신규 추가 자료]\n{new_text}\n\n기존 노트와 신규 자료를 통합해 더 완성도 높은 마스터 노트로 업데이트하세요."
    else:
        prompt = f"[카테고리]: {category}\n\n[신규 자료]\n{new_text}\n\n이 카테고리의 최초 마스터 노트를 작성하세요."

    response = call_gemini_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2
        )
    )
    text = response.text
    # 1) ```svg ... ``` 또는 ```html ... ``` 코드 블록 껍데기 자동 제거
    text = re.sub(r"```(?:svg|html|xml)?\s*(<svg[\s\S]*?</svg>)\s*```", r"\1", text, flags=re.IGNORECASE)
    # 2) <svg> ~ </svg> 내부의 빈 줄(엔터 두 번) 자동 제거 (옵시디언 렌더링 깨짐 방지)
    def clean_svg(match):
        svg_block = match.group(0)
        return "\n".join(line.strip() for line in svg_block.splitlines() if line.strip())
    text = re.sub(r"<svg[\s\S]*?</svg>", clean_svg, text, flags=re.IGNORECASE)
    return text

import re

def render_markdown_with_svg(md_text: str):
    """마크다운 안의 ```svg ... ``` 블록을 찾아 실제 벡터 도면 이미지로 렌더링"""
    parts = re.split(r"(<svg[\s\S]*?</svg>)", md_text, flags=re.IGNORECASE)
    for part in parts:
        if part.strip().lower().startswith("<svg"):
            svg_code = part.strip()
            st.markdown(
                f'<div style="background:#ffffff; padding:16px; border:1px solid #e0e0e0; '
                f'border-radius:8px; margin:12px 0; text-align:center; overflow-x:auto;">'
                f'{svg_code}</div>',
                unsafe_allow_html=True
            )
        elif part.strip():
            st.markdown(part)
            
# ---------------- 메인 UI (2개 탭) ----------------
tab_upload, tab_vault = st.tabs(["📤 자료 추가 및 자동 누적", "📂 내 노트 보관함 (열람·편집)"])

# [탭 1] 업로드 및 누적 병합
with tab_upload:
    st.subheader("서브노트 추가 업로드")
    uploaded_files = st.file_uploader(
        "PDF, JPG, PNG 파일 드래그 앤 드롭 (기존 공종 노트와 자동 병합됩니다)",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True
    )

    if uploaded_files and st.button("🚀 분석 및 기존 노트에 누적 병합"):
        categories = {}
        progress_bar = st.progress(0)
        status_text = st.empty()

        for idx, file in enumerate(uploaded_files):
            status_text.text(f"[{idx+1}/{len(uploaded_files)}] '{file.name}' 분석 및 분류 중...")
            g_file = upload_to_gemini(file)
            analysis = analyze_and_classify(g_file, file.name)
            cat = analysis.get("category", "기타_미분류")
            categories.setdefault(cat, []).append(analysis)
            client.files.delete(name=g_file.name)
            progress_bar.progress((idx + 1) / len(uploaded_files))

        for cat, items in categories.items():
            status_text.text(f"'{cat}' 기존 노트 확인 및 신규 자료 누적 병합 중...")
            existing_md, sha, path = get_existing_note(cat)
            merged_md = synthesize_and_merge_note(cat, existing_md, items)
            save_note_to_github(path, merged_md, sha, message=f"Merge {len(items)} files into {cat}")
            st.success(f"✅ `{path}` 저장/업데이트 완료! ({len(items)}건 누적 반영)")

        status_text.empty()
        st.info("이제 상단의 **'📂 내 노트 보관함'** 탭에서 누적된 결과를 확인하고 직접 편집할 수 있습니다.")

# [탭 2] 보관함 (폴더 열람, 직접 편집, 다운로드)
with tab_vault:
    st.subheader("공종별 누적 마스터 노트 관리")
    saved_files = list_saved_notes()

    if not saved_files:
        st.warning("아직 저장된 마스터 노트가 없습니다. 첫 번째 탭에서 자료를 업로드해 보세요.")
    else:
        file_names = [f.name for f in saved_files]
        selected_name = st.selectbox("열람/편집할 공종 노트 선택", file_names)
        target_file = next(f for f in saved_files if f.name == selected_name)

        current_content = target_file.decoded_content.decode("utf-8")

        col_view, col_edit = st.columns(2)
        with col_view:
            st.markdown("### 👁️ 미리보기")
            render_markdown_with_svg(current_content)

        with col_edit:
            st.markdown("### ✏️ 직접 편집 (수정 후 저장)")
            edited_content = st.text_area(
                "마크다운 원문 편집",
                value=current_content,
                height=500,
                label_visibility="collapsed"
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("💾 수정 저장", use_container_width=True):
                    save_note_to_github(
                        target_file.path,
                        edited_content,
                        target_file.sha,
                        message=f"Manual edit: {selected_name}"
                    )
                    st.success("저장 완료!")
                    st.rerun()
            with c2:
                st.download_button(
                    label="📥 .md 다운로드",
                    data=edited_content.encode("utf-8"),
                    file_name=selected_name,
                    mime="text/markdown",
                    use_container_width=True
                )
            with c3:
                if st.button("🗑️ 노트 삭제", use_container_width=True):
                    st.session_state["confirm_delete_file"] = selected_name

            # 삭제 재확인 경고창
            if st.session_state.get("confirm_delete_file") == selected_name:
                st.warning(f"⚠️ **'{selected_name}'** 파일을 정말 삭제하시겠습니까? (GitHub에서도 삭제됩니다)")
                dc1, dc2 = st.columns(2)
                with dc1:
                    if st.button("✅ 예, 삭제합니다", type="primary", use_container_width=True):
                        delete_note_from_github(
                            target_file.path,
                            target_file.sha,
                            message=f"Delete note: {selected_name}"
                        )
                        st.session_state["confirm_delete_file"] = None
                        st.success(f"'{selected_name}' 삭제 완료!")
                        st.rerun()
                with dc2:
                    if st.button("❌ 취소", use_container_width=True):
                        st.session_state["confirm_delete_file"] = None
                        st.rerun()
