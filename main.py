import streamlit as st
import requests
from bs4 import BeautifulSoup
import google.generativeai as genai
import time

# --- Configuration & Setup ---
st.set_page_config(
    page_title="Mishlei Review",
    page_icon="📜",
    layout="wide"
)

# Custom CSS for better readability
st.markdown("""
    <style>
    .source-card {
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 20px;
        margin-bottom: 20px;
        border: 1px solid #dcdcdc;
    }
    .hebrew-text {
        font-family: 'David', serif;
        direction: rtl;
        text-align: right;
        font-size: 1.3em;
    }
    </style>
""", unsafe_allow_html=True)

# --- Fetcher Functions ---

def fetch_sefaria(chapter):
    """Fetches text from Sefaria API."""
    url = f"https://www.sefaria.org/api/texts/Proverbs.{chapter}?context=0"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            data = response.json()
            hebrew = data.get('he', [])
            english = data.get('text', [])
            
            combined_text = ""
            # Interleave Hebrew and English
            for i, (h, e) in enumerate(zip(hebrew, english)):
                combined_text += f"Verse {i+1}:\n{h}\n{e}\n\n"
                
            return {
                "url": f"https://www.sefaria.org/Proverbs.{chapter}",
                "text": combined_text,
                "status": "Success"
            }
        return {"url": url, "text": "Error fetching from Sefaria.", "status": "Error"}
    except Exception as e:
        return {"url": url, "text": f"Connection Error: {str(e)}", "status": "Error"}

def fetch_chabad(chapter):
    """
    Fetches from Chabad.org.
    Base AID for Chapter 1 is 16372. Assumes sequential IDs for subsequent chapters.
    """
    base_aid = 16372
    current_aid = base_aid + (chapter - 1)
    url = f"https://www.chabad.org/library/bible_cdo/aid/{current_aid}/jewish/Chapter-{chapter}.htm"
    
    headers = {'User-Agent': 'Mozilla/5.0 (Streamlit App)'}
    try:
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            soup = BeautifulSoup(response.content, 'html.parser')
            # Chabad text is usually in 'co_bible_content' or 'article-body'
            content_div = soup.find('div', class_='co_bible_content') or soup.find('div', class_='article-body')
            
            text = content_div.get_text(separator='\n', strip=True) if content_div else "Text extraction failed."
            return {"url": url, "text": text[:5000], "status": "Success"} # Limit text for AI context window
        return {"url": url, "text": "Error fetching from Chabad.", "status": "Error"}
    except Exception as e:
        return {"url": url, "text": f"Connection Error: {str(e)}", "status": "Error"}

def fetch_nafshi(chapter):
    """Scrapes Nafshi.org category page to find the specific chapter link."""
    category_url = "https://nafshi.org/category/mishlei/"
    headers = {'User-Agent': 'Mozilla/5.0 (Streamlit App)'}
    
    try:
        # 1. Get Category Page
        response = requests.get(category_url, headers=headers)
        if response.status_code != 200:
            return {"url": category_url, "text": "Could not reach Nafshi category page.", "status": "Error"}
            
        soup = BeautifulSoup(response.content, 'html.parser')
        links = soup.find_all('a', href=True)
        
        # 2. Find link matching "Mishlei XX"
        target_slugs = [f"mishlei-{chapter:02d}", f"chapter-{chapter}"]
        found_url = None
        
        for link in links:
            href = link['href'].lower()
            text = link.get_text().lower()
            if any(slug in href for slug in target_slugs) or f"mishlei {chapter:02d}" in text:
                found_url = link['href']
                break
        
        if not found_url:
            return {
                "url": category_url, 
                "text": "Could not auto-locate specific article link on Nafshi.org for this chapter.", 
                "status": "Warning"
            }

        # 3. Fetch Article Content
        article_resp = requests.get(found_url, headers=headers)
        if article_resp.status_code == 200:
            art_soup = BeautifulSoup(article_resp.content, 'html.parser')
            content = art_soup.find('div', class_='entry-content')
            text = content.get_text(separator='\n', strip=True) if content else "No content text found."
            return {"url": found_url, "text": text[:5000], "status": "Success"}
            
        return {"url": found_url, "text": "Error loading article.", "status": "Error"}

    except Exception as e:
        return {"url": category_url, "text": f"Scraping Error: {str(e)}", "status": "Error"}

# --- Main App Logic ---

def main():
    # Sidebar for Inputs
    with st.sidebar:
        st.header("Settings")
        api_key = st.text_input("Gemini API Key", type="password", help="Required for AI Summary")
        st.info("Get a key from [Google AI Studio](https://aistudio.google.com/app/apikey)")
        st.divider()
        st.write("Created with Streamlit")

    st.title("📜 Mishlei (Proverbs) Review")
    st.markdown("Enter a chapter number to aggregate sources from **Sefaria**, **Nafshi**, and **Chabad**.")

    # Input Mechanism
    col1, col2 = st.columns([1, 3])
    with col1:
        chapter = st.number_input("Perek (Chapter)", min_value=1, max_value=31, value=1)
    with col2:
        st.write("") # Spacer
        st.write("") 
        analyze_btn = st.button("Analyze Perek", type="primary", use_container_width=True)

    if analyze_btn:
        # Progress Indicators
        status_container = st.status("Gathering sources...", expanded=True)
        
        status_container.write("📚 Fetching Sefaria text...")
        sefaria_res = fetch_sefaria(chapter)
        
        status_container.write("🕯️ Fetching Chabad commentary...")
        chabad_res = fetch_chabad(chapter)
        
        status_container.write("📖 Searching Nafshi.org...")
        nafshi_res = fetch_nafshi(chapter)
        
        status_container.update(label="Resources Loaded", state="complete", expanded=False)

        # Tabs for Display
        tabs = st.tabs(["✨ AI Insight", "Sefaria Text", "Chabad Rashi", "Nafshi Article"])

        # Tab 1: AI Summary
        with tabs[0]:
            if not api_key:
                st.warning("⚠️ Please enter a Google Gemini API Key in the sidebar to generate the summary.")
                st.write("You can still view the raw sources in the other tabs.")
            else:
                try:
                    genai.configure(api_key=api_key)
                    model = genai.GenerativeModel('gemini-1.5-flash')
                    
                    with st.spinner("Analyzing text and generating commentary..."):
                        # Construct Prompt
                        prompt = f"""
                        Analyze Mishlei (Proverbs) Chapter {chapter}.
                        
                        Source 1 (Text): {sefaria_res['text'][:2000]}
                        Source 2 (Chabad/Rashi): {chabad_res['text'][:2000]}
                        Source 3 (Nafshi): {nafshi_res['text'][:2000]}
                        
                        Task:
                        1. Provide a concise summary of the Perek's theme.
                        2. Extract 3 major commentaries or insights found in these texts, citing the source (e.g., "According to Rashi/Chabad..." or "Nafshi explains...").
                        3. List 2 practical life lessons derived from this chapter.
                        """
                        
                        response = model.generate_content(prompt)
                        st.markdown(response.text)
                except Exception as e:
                    st.error(f"AI Error: {str(e)}")

        # Tab 2: Sefaria
        with tabs[1]:
            st.markdown(f"### [View on Sefaria]({sefaria_res['url']})")
            st.text_area("Original Text", sefaria_res['text'], height=500)

        # Tab 3: Chabad
        with tabs[2]:
            st.markdown(f"### [View on Chabad]({chabad_res['url']})")
            st.info("Note: Content scraped from Chabad.org. Formatting may vary.")
            st.write(chabad_res['text'])

        # Tab 4: Nafshi
        with tabs[3]:
            st.markdown(f"### [View on Nafshi]({nafshi_res['url']})")
            if nafshi_res['status'] == "Warning":
                st.warning(nafshi_res['text'])
            else:
                st.write(nafshi_res['text'])

if __name__ == "__main__":
    main()
