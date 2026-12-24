import os
import json
import tempfile
import streamlit as st
from google import genai
from google.genai import types

# 페이지 기본 설정
st.set_page_config(page_title="시공기술사 서브노트 자동 통합기", layout="wide")
st.title("🏗️ 시공기술사 서브노트 자동 분류 & 마스터 노트 생성기")
st.caption("PDF, JPG, PNG 파일을 주제 상관없이 드래그 앤 드롭하면 자동 분류 후 [빈출 핵심 + 차별화 Kick] 노트로 통합합니다.")

# 사이드바: API 키 입력
with st.sidebar:
    st.header("설정")
    api_key = st.text_input("Gemini API Key", type="password", value=os.getenv("GEMINI_API_KEY", ""))
    st.markdown("---")
    st.markdown("**동작 방식**\n1. 무작위 파일 업로드\n2. 공종/주제별 자동 분류\n3. 공통 핵심 + 차별화 Kick 융합\n4. 마스터 노트(`.md`) 다운로드")

if not api_key:
    st.warning("좌측 사이드바에 Gemini API Key를 입력하거나 환경변수(`GEMINI_API_KEY`)를 설정하세요.")
    st.stop()

client = genai.Client(api_key=api_key)

def upload_to_gemini(uploaded_file):
    """Streamlit 업로드 파일을 임시 파일로 저장 후 Gemini File API에 업로드"""
    suffix = os.path.splitext(uploaded_file.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        tmp_path = tmp.name
    try:
        gemini_file = client.files.upload(file=tmp_path)
        return gemini_file
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

def analyze_and_classify(gemini_file, filename: str) -> dict:
    """개별 파일의 내용을 추출하고 건축시공기술사 카테고리/주제 자동 분류"""
    prompt = """
    이 자료(시공기술사 서브노트 PDF/이미지)의 내용을 분석하여 반드시 아래 JSON 형식으로만 응답하세요.
    {
      "category": "대분류 공종 (예: 토공사, 기초공사, 철근콘크리트공사, 철골공사, 방수/방습공사, 마감공사, 가설/공정/품질관리 등 중 택1)",
      "sub_topic": "세부 핵심 주제명 (예: 매스콘크리트 온도균열, 흙막이 계측관리 등)",
      "key_points": "자료 내 모든 핵심 키워드, 수치, 기준(KCS), 원인, 대책, 도식화된 내용을 누락 없이 명사형·개조식으로 상세 추출"
    }
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[gemini_file, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1
        )
    )
    result = json.loads(response.text)
    # Gemini가 리스트([{...}, {...}])로 반환하면 첫 번째 항목만 꺼내어 딕셔너리로 변환
    if isinstance(result, list):
        result = result[0] if len(result) > 0 else {}
    result["filename"] = filename
    return result

def synthesize_master_note(category: str, items: list) -> str:
    """같은 카테고리로 묶인 자료들을 [중복 핵심 + 차별화 Kick]으로 융합"""
    combined_text = ""
    for i, item in enumerate(items, 1):
        combined_text += f"\n### [자료 {i}: {item['filename']} | 세부주제: {item['sub_topic']}]\n{item['key_points']}\n"

    system_instruction = """
    당신은 건축시공기술사 수석 합격자이자 채점위원 수준의 멘토입니다.
    제공된 동일 카테고리의 여러 서브노트 분석 데이터를 교차 검증하여 시험장에서 즉시 현출 가능한 '최적 마스터 답안노트'를 작성하세요.

    [핵심 작성 원칙]
    1. 문체: 서술형 금지. 반드시 명사형 종결, 개조식, 핵심 키워드·수치 중심 압축.
    2. 융합 전략:
       - [★ 빈출·공통 핵심]: 다수 자료에서 공통으로 중복 등장하는 필수 이론, 메커니즘, 원인/대책.
       - [💡 차별화 Kick]: 소수(1~2개) 자료에만 등장하지만 고득점을 가르는 최신 기준(KCS), 특수 수치, 현장 적용 사례, 차별화 아이템.
    3. 구조: 기술사 표준 목차 준수 (개요 → 분류/원리/메커니즘 → 문제점/원인 → 대책/시공 유의사항 → 결론/현장 제언).
    4. 시각화 가이드: 암기 효율을 높이기 위한 '마크다운 비교 표(Table)'와 답안지에 그릴 수 있는 '미니멀 도해/단면도 스케치 아이디어' 반드시 포함.
    """

    prompt = f"""
    [통합 카테고리]: {category}
    [포함된 자료 수]: {len(items)}건

    아래 자료들을 교차 분석하여 '{category}' 분야의 통합 마스터 답안노트를 작성하세요.
    {combined_text}
    """

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2
        )
    )
    return response.text

# 파일 드래그 앤 드롭 업로더
uploaded_files = st.file_uploader(
    "서브노트 파일 업로드 (PDF, JPG, PNG 다중 선택/드래그 앤 드롭 가능)",
    type=["pdf", "jpg", "jpeg", "png"],
    accept_multiple_files=True
)

if uploaded_files and st.button("🚀 자동 분류 및 마스터 노트 통합 시작"):
    categories = {}
    progress_bar = st.progress(0)
    status_text = st.empty()

    # 1단계: 파일별 인식 및 자동 분류
    for idx, file in enumerate(uploaded_files):
        status_text.text(f"[{idx+1}/{len(uploaded_files)}] '{file.name}' 분석 및 공종 분류 중...")
        g_file = upload_to_gemini(file)
        analysis = analyze_and_classify(g_file, file.name)
        
        cat = analysis.get("category", "기타/미분류")
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(analysis)
        
        # 임시 업로드된 Gemini 파일 정리 (용량 관리)
        client.files.delete(name=g_file.name)
        progress_bar.progress((idx + 1) / len(uploaded_files))

    status_text.text("카테고리별 [빈출 핵심 + 차별화 Kick] 통합 마스터 노트 생성 중...")

    # 2단계: 카테고리별 마스터 노트 생성
    st.success(f"총 {len(uploaded_files)}개 파일 → {len(categories)}개 카테고리로 자동 분류 완료!")
    
    full_export_md = "# 건축시공기술사 통합 마스터 답안노트\n\n"
    tabs = st.tabs(list(categories.keys()))

    for tab, (cat, items) in zip(tabs, categories.items()):
        with tab:
            st.caption(f"포함된 파일: {', '.join([x['filename'] for x in items])}")
            with st.spinner(f"'{cat}' 마스터 노트 융합 중..."):
                master_md = synthesize_master_note(cat, items)
                st.markdown(master_md)
                full_export_md += f"\n---\n## {cat}\n\n{master_md}\n"

    # 전체 결과 다운로드 버튼
    st.download_button(
        label="📥 전체 마스터 노트(.md) 다운로드",
        data=full_export_md.encode("utf-8"),
        file_name="시공기술사_마스터노트.md",
        mime="text/markdown"
    )
    status_text.empty()
