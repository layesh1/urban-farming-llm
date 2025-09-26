# urban_farming_pipeline.py
import os
import requests
from bs4 import BeautifulSoup
from openai import OpenAI
from pathlib import Path
import time
import json
from typing import List, Dict, Any
import pandas as pd
from datetime import datetime, timezone
import re

# Supabase imports
from supabase import create_client, Client

class UrbanFarmingPipeline:
    """
    Complete pipeline for collecting, structuring, and storing urban farming data.
    """
    
    def __init__(self, openai_api_key: str, openai_endpoint: str, deployment: str,
                 supabase_url: str, supabase_key: str):
        """Initialize with API credentials."""
        self.client = OpenAI(
            api_key=openai_api_key,
            base_url=openai_endpoint
        )
        self.deployment = deployment
        
        # Supabase client
        self.supabase: Client = create_client(supabase_url, supabase_key)
        
        # Data sources
        self.sources = [
            "https://www.epa.gov/brownfields/urban-agriculture",
            "https://www.usda.gov/topics/urban",
            "https://sustainablereview.com/urban-farming/",
            "https://www.worldbank.org/en/topic/urbandevelopment/brief/urban-agriculture",
        ]
        
        Path("data").mkdir(exist_ok=True)
    
    def extract_web_content(self, url: str) -> str:
        """Extract main text content from a web page."""
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Remove unwanted elements
            for element in soup(["script", "style", "nav", "footer", "header"]):
                element.decompose()
            
            # Get main content
            content_selectors = ['main', 'article', '.content', '#content', '.post-content']
            text_content = ""
            
            for selector in content_selectors:
                elements = soup.select(selector)
                if elements:
                    text_content = " ".join([elem.get_text() for elem in elements])
                    break
            
            if not text_content:
                body = soup.find('body')
                text_content = body.get_text() if body else soup.get_text()
            
            # Clean text
            lines = (line.strip() for line in text_content.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text_content = ' '.join(chunk for chunk in chunks if chunk)
            
            return text_content
            
        except Exception as e:
            print(f"Error extracting from {url}: {str(e)}")
            return ""
    
    def collect_data(self) -> List[Dict[str, str]]:
        """Collect data from all sources."""
        print("🌱 Collecting urban farming data...")
        collected_data = []
        
        for i, url in enumerate(self.sources, 1):
            print(f"📄 Source {i}/{len(self.sources)}: {url}")
            content = self.extract_web_content(url)
            
            if content and len(content) > 200:
                collected_data.append({
                    "source_url": url,
                    "raw_content": content,
                    "extracted_at": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ Collected {len(content)} characters")
            
            time.sleep(1)  # Be respectful
        
        return collected_data
    
    def structure_with_llm(self, raw_data: List[Dict]) -> List[Dict]:
        """
        STRUCTURER: Convert raw content to structured JSON using LLM.
        """
        print("🤖 Structuring data with GPT-4o...")
        
        structured_records = []
        
        for i, item in enumerate(raw_data):
            # Truncate content if too long
            content = item["raw_content"]
            if len(content) > 8000:
                content = content[:8000] + "...[truncated]"
            
            prompt = f"""
            Extract structured information from this urban farming web content and return ONLY valid JSON.
            
            Required JSON schema:
            {{
                "id": "unique_identifier_string",
                "title": "descriptive title of the content",
                "summary": "2-3 sentence summary of key points",
                "key_topics": ["topic1", "topic2", "topic3"],
                "initiatives": ["initiative1", "initiative2"],
                "benefits": ["benefit1", "benefit2"],
                "challenges": ["challenge1", "challenge2"],
                "source_url": "{item['source_url']}",
                "extracted_at": "{item['extracted_at']}"
            }}
            
            Content to analyze:
            {content}
            
            Return ONLY the JSON object, no other text:
            """
            
            try:
                response = self.client.chat.completions.create(
                    model=self.deployment,
                    messages=[
                        {"role": "system", "content": "You are a data extraction expert. Return only valid JSON, no markdown or additional text."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=800,
                    temperature=0.3
                )
                
                json_text = response.choices[0].message.content.strip()
                
                # Clean potential markdown formatting
                json_text = re.sub(r'^```json\s*', '', json_text)
                json_text = re.sub(r'\s*```$', '', json_text)
                
                # Validate JSON
                structured_data = json.loads(json_text)
                
                # Add metadata
                structured_data["processed_at"] = datetime.now(timezone.utc).isoformat()
                structured_data["id"] = f"urban_farm_{i+1}_{int(time.time())}"
                
                structured_records.append(structured_data)
                print(f"✅ Structured record {i+1}: {structured_data.get('title', 'Untitled')}")
                
            except json.JSONDecodeError as e:
                print(f"❌ JSON parsing error for record {i+1}: {e}")
                print(f"Raw response: {json_text[:200]}...")
                continue
            except Exception as e:
                print(f"❌ Error processing record {i+1}: {e}")
                continue
        
        # Save structured data
        with open("data/structured_urban_farming.json", "w", encoding="utf-8") as f:
            json.dump(structured_records, f, indent=2, ensure_ascii=False)
        
        print(f"💾 Saved {len(structured_records)} structured records")
        return structured_records
    
    def load_to_supabase(self, structured_data: List[Dict]) -> bool:
        """
        LOADER: Load structured data into Supabase.
        """
        print("📊 Loading data to Supabase...")
        
        if not structured_data:
            print("❌ No data to load")
            return False
        
        try:
            # Create DataFrame
            df = pd.DataFrame(structured_data)
            
            # Add updated_at timestamp
            df['updated_at'] = datetime.now(timezone.utc).isoformat()
            
            # Convert arrays to JSON strings for Supabase
            array_columns = ['key_topics', 'initiatives', 'benefits', 'challenges']
            for col in array_columns:
                if col in df.columns:
                    df[col] = df[col].apply(json.dumps)
            
            print(f"📋 DataFrame created with {len(df)} rows")
            
            # Insert/upsert to Supabase
            records = df.to_dict('records')
            
            # Try to upsert (insert or update if exists)
            result = self.supabase.table('urban_farming_data').upsert(
                records,
                on_conflict='id'
            ).execute()
            
            print(f"✅ Successfully loaded {len(records)} records to Supabase")
            return True
            
        except Exception as e:
            print(f"❌ Error loading to Supabase: {e}")
            return False
    
    def run_complete_pipeline(self) -> Dict:
        """Run the complete pipeline."""
        print("🚀 Starting Complete Urban Farming Pipeline")
        print("=" * 60)
        
        start_time = time.time()
        
        # Step 1: Collect raw data
        raw_data = self.collect_data()
        if not raw_data:
            return {"error": "No data collected"}
        
        # Step 2: Structure with LLM
        structured_data = self.structure_with_llm(raw_data)
        if not structured_data:
            return {"error": "No data structured"}
        
        # Step 3: Load to Supabase
        load_success = self.load_to_supabase(structured_data)
        
        # Step 4: Generate report
        end_time = time.time()
        
        report = {
            "pipeline_status": "completed" if load_success else "partial",
            "raw_records_collected": len(raw_data),
            "structured_records": len(structured_data),
            "supabase_load_success": load_success,
            "processing_time_seconds": round(end_time - start_time, 2),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        with open("data/pipeline_report.json", "w") as f:
            json.dump(report, f, indent=2)
        
        print(f"\n🎉 Pipeline completed in {report['processing_time_seconds']} seconds!")
        print(f"📊 {report['structured_records']} records processed")
        
        return report


def main():
    """Main execution with your credentials."""
    
    # OpenAI Configuration (your provided settings)
    OPENAI_ENDPOINT = "https://cdong1--azure-proxy-web-app.modal.run"
    OPENAI_API_KEY = "supersecretkey"
    DEPLOYMENT = "gpt-4o"
    
    # Supabase Configuration
    SUPABASE_URL = "https://aozkgagtxytqznwubuhl.supabase.co"  
    SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFvemtnYWd0eHl0cXpud3VidWhsIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTg4NTQ2NDcsImV4cCI6MjA3NDQzMDY0N30.0ADQ8QGortCyf8S0hynI5zSG-yzgFlBeuNe-xBaDN58"
    
    # Check if Supabase is configured
    if SUPABASE_URL == "your-supabase-url":
        print("⚠️  Supabase not configured - running in LOCAL MODE")
        print("   Data will be saved to local files only")
        print("   To use Supabase:")
        print("   1. Go to https://supabase.com")
        print("   2. Create a new project") 
        print("   3. Get your URL and anon key from Settings > API")
        print("   4. Update the credentials in this file")
        print()
        
        # Run without Supabase
        run_local_only_pipeline()
        return
    
    # Initialize pipeline
    pipeline = UrbanFarmingPipeline(
        openai_api_key=OPENAI_API_KEY,
        openai_endpoint=OPENAI_ENDPOINT,
        deployment=DEPLOYMENT,
        supabase_url=SUPABASE_URL,
        supabase_key=SUPABASE_KEY
    )
    
    # Run complete pipeline
    results = pipeline.run_complete_pipeline()
    
    if results.get("pipeline_status") == "completed":
        print("\n✅ SUCCESS: Data is now in Supabase!")
        print("   Next steps:")
        print("   1. Check your Supabase dashboard")
        print("   2. Run the Streamlit app to visualize data")
    else:
        print(f"\n⚠️  Pipeline status: {results.get('pipeline_status')}")


def run_local_only_pipeline():
    """Run pipeline saving to local files only."""
    from openai import OpenAI
    import time
    
    # OpenAI setup
    OPENAI_ENDPOINT = "https://cdong1--azure-proxy-web-app.modal.run"
    OPENAI_API_KEY = "supersecretkey"
    DEPLOYMENT = "gpt-4o"
    
    client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_ENDPOINT)
    
    print("🚀 Starting LOCAL Urban Farming Pipeline")
    print("=" * 60)
    
    # Step 1: Collect data (simplified)
    sources = [
        "https://www.epa.gov/brownfields/urban-agriculture",
        "https://sustainablereview.com/urban-farming/",
    ]
    
    print("🌱 Collecting data from sources...")
    raw_data = []
    
    for i, url in enumerate(sources, 1):
        print(f"📄 Source {i}: {url}")
        try:
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            response = requests.get(url, headers=headers, timeout=10)
            
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Simple text extraction
            for element in soup(["script", "style", "nav", "footer"]):
                element.decompose()
            
            text = soup.get_text()
            lines = (line.strip() for line in text.splitlines())
            text = ' '.join(chunk for chunk in lines if chunk)
            
            if len(text) > 500:
                raw_data.append({
                    "source_url": url,
                    "content": text[:5000],  # Limit for demo
                    "extracted_at": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ Collected {len(text)} characters")
        except Exception as e:
            print(f"❌ Error with {url}: {e}")
        
        time.sleep(1)
    
    # Step 2: Structure with LLM
    print("\n🤖 Structuring data with GPT-4o...")
    structured_data = []
    
    for i, item in enumerate(raw_data):
        prompt = f"""
        Extract key information from this urban farming content and return ONLY valid JSON:
        
        {{
            "id": "urban_farm_{i+1}",
            "title": "descriptive title",
            "summary": "brief 2-sentence summary", 
            "key_topics": ["topic1", "topic2"],
            "source_url": "{item['source_url']}",
            "extracted_at": "{item['extracted_at']}"
        }}
        
        Content: {item['content'][:2000]}...
        
        Return only JSON:
        """
        
        try:
            response = client.chat.completions.create(
                model=DEPLOYMENT,
                messages=[
                    {"role": "system", "content": "Return only valid JSON, no other text."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=300,
                temperature=0.3
            )
            
            json_text = response.choices[0].message.content.strip()
            json_text = json_text.replace('```json', '').replace('```', '')
            
            structured_item = json.loads(json_text)
            structured_data.append(structured_item)
            print(f"✅ Structured: {structured_item.get('title', 'Untitled')}")
            
        except Exception as e:
            print(f"❌ Error structuring item {i+1}: {e}")
    
    # Step 3: Save locally
    Path("data").mkdir(exist_ok=True)
    
    with open("data/structured_data.json", "w") as f:
        json.dump(structured_data, f, indent=2)
    
    # Create simple CSV
    if structured_data:
        df = pd.DataFrame(structured_data)
        df.to_csv("data/urban_farming_data.csv", index=False)
        
        print(f"\n✅ SUCCESS: Processed {len(structured_data)} records")
        print("📁 Files saved:")
        print("   • data/structured_data.json")
        print("   • data/urban_farming_data.csv")
        print("\n📊 Sample record:")
        print(f"   Title: {structured_data[0].get('title', 'N/A')}")
        print(f"   Topics: {structured_data[0].get('key_topics', [])}")
    else:
        print("❌ No data was structured successfully")


if __name__ == "__main__":
    main()