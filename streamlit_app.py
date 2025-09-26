# streamlit_app.py
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from supabase import create_client, Client
import json
from datetime import datetime
import altair as alt

# Configure Streamlit page
st.set_page_config(
    page_title="Urban Farming Intelligence Dashboard",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded"
)

@st.cache_data
def load_data_from_supabase():
    """Load data from Supabase with caching."""
    try:
        # TODO: Replace with your Supabase credentials
        SUPABASE_URL = "https://aozkgagtxytqznwubuhl.supabase.co"
        SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFvemtnYWd0eHl0cXpud3VidWhsIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTg4NTQ2NDcsImV4cCI6MjA3NDQzMDY0N30.0ADQ8QGortCyf8S0hynI5zSG-yzgFlBeuNe-xBaDN58"
        
        supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
        
        # Query all data
        response = supabase.table('urban_farming_data').select("*").execute()
        
        if response.data:
            df = pd.DataFrame(response.data)
            
            # Parse JSON arrays back to lists
            array_columns = ['key_topics', 'initiatives', 'benefits', 'challenges']
            for col in array_columns:
                if col in df.columns:
                    df[col] = df[col].apply(lambda x: json.loads(x) if isinstance(x, str) else x)
            
            # Convert timestamps
            for col in ['extracted_at', 'processed_at', 'updated_at']:
                if col in df.columns:
                    df[col] = pd.to_datetime(df[col])
            
            return df
        else:
            return pd.DataFrame()
            
    except Exception as e:
        st.error(f"Error loading data: {e}")
        return pd.DataFrame()

def create_topic_analysis(df):
    """Create topic frequency analysis."""
    if df.empty or 'key_topics' not in df.columns:
        return None
    
    # Extract all topics
    all_topics = []
    for topics_list in df['key_topics'].dropna():
        if isinstance(topics_list, list):
            all_topics.extend(topics_list)
    
    if not all_topics:
        return None
    
    # Count topic frequencies
    topic_counts = pd.Series(all_topics).value_counts().head(10)
    
    fig = px.bar(
        x=topic_counts.values,
        y=topic_counts.index,
        orientation='h',
        title="Top 10 Urban Farming Topics",
        labels={'x': 'Frequency', 'y': 'Topics'},
        color=topic_counts.values,
        color_continuous_scale='Viridis'
    )
    fig.update_layout(height=500, showlegend=False)
    
    return fig

def create_benefits_challenges_chart(df):
    """Create benefits vs challenges comparison."""
    if df.empty:
        return None
    
    benefits_count = 0
    challenges_count = 0
    
    for _, row in df.iterrows():
        if isinstance(row.get('benefits'), list):
            benefits_count += len(row['benefits'])
        if isinstance(row.get('challenges'), list):
            challenges_count += len(row['challenges'])
    
    fig = go.Figure(data=[
        go.Bar(name='Benefits', x=['Urban Farming'], y=[benefits_count], marker_color='green'),
        go.Bar(name='Challenges', x=['Urban Farming'], y=[challenges_count], marker_color='red')
    ])
    
    fig.update_layout(
        title='Benefits vs Challenges Mentioned',
        barmode='group',
        height=400
    )
    
    return fig

def create_timeline_chart(df):
    """Create timeline of data extraction."""
    if df.empty or 'extracted_at' not in df.columns:
        return None
    
    timeline_data = df.groupby(df['extracted_at'].dt.date).size().reset_index()
    timeline_data.columns = ['Date', 'Records']
    
    fig = px.line(
        timeline_data, 
        x='Date', 
        y='Records',
        title='Data Collection Timeline',
        markers=True
    )
    fig.update_layout(height=400)
    
    return fig

def main():
    """Main Streamlit app."""
    
    # Header
    st.title("🌱 Urban Farming Intelligence Dashboard")
    st.markdown("**Real-time insights into sustainable urban agriculture initiatives**")
    
    # Load data
    with st.spinner("Loading data from Supabase..."):
        df = load_data_from_supabase()
    
    if df.empty:
        st.warning("No data found. Please run the data collection pipeline first.")
        st.info("To collect data: `python3 urban_farming_pipeline.py`")
        return
    
    # Sidebar stats
    st.sidebar.header("📊 Data Overview")
    st.sidebar.metric("Total Records", len(df))
    st.sidebar.metric("Data Sources", df['source_url'].nunique() if 'source_url' in df.columns else 0)
    
    if 'processed_at' in df.columns:
        latest_update = df['processed_at'].max()
        st.sidebar.metric("Latest Update", latest_update.strftime("%Y-%m-%d %H:%M"))
    
    # Main content tabs
    tab1, tab2, tab3, tab4 = st.tabs(["📋 Data Table", "📊 Analytics", "🔍 Topic Analysis", "📈 Trends"])
    
    with tab1:
        st.header("Latest Urban Farming Records")
        
        # Display filters
        col1, col2 = st.columns(2)
        
        with col1:
            if 'source_url' in df.columns:
                sources = st.multiselect(
                    "Filter by Source",
                    options=df['source_url'].unique(),
                    default=df['source_url'].unique()
                )
                filtered_df = df[df['source_url'].isin(sources)]
            else:
                filtered_df = df
        
        with col2:
            show_columns = st.multiselect(
                "Select Columns",
                options=['title', 'summary', 'source_url', 'processed_at'],
                default=['title', 'summary', 'source_url']
            )
        
        # Display table
        if show_columns:
            display_df = filtered_df[show_columns].copy()
            
            # Format for display
            if 'processed_at' in display_df.columns:
                display_df['processed_at'] = display_df['processed_at'].dt.strftime("%Y-%m-%d %H:%M")
            
            st.dataframe(
                display_df,
                use_container_width=True,
                height=500
            )
        
        # Download button
        if st.button("Download Data as CSV"):
            csv = filtered_df.to_csv(index=False)
            st.download_button(
                label="📥 Download CSV",
                data=csv,
                file_name=f"urban_farming_data_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv"
            )
    
    with tab2:
        st.header("Urban Farming Analytics")
        
        col1, col2 = st.columns(2)
        
        with col1:
            # Benefits vs Challenges
            benefits_fig = create_benefits_challenges_chart(df)
            if benefits_fig:
                st.plotly_chart(benefits_fig, use_container_width=True)
        
        with col2:
            # Source distribution
            if 'source_url' in df.columns:
                source_counts = df['source_url'].value_counts()
                fig = px.pie(
                    values=source_counts.values,
                    names=source_counts.index,
                    title="Data Sources Distribution"
                )
                st.plotly_chart(fig, use_container_width=True)
        
        # Timeline
        timeline_fig = create_timeline_chart(df)
        if timeline_fig:
            st.plotly_chart(timeline_fig, use_container_width=True)
    
    with tab3:
        st.header("Topic Analysis")
        
        # Topic frequency chart
        topic_fig = create_topic_analysis(df)
        if topic_fig:
            st.plotly_chart(topic_fig, use_container_width=True)
        
        # Topic details
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("🎯 Key Benefits")
            all_benefits = []
            for benefits_list in df['benefits'].dropna():
                if isinstance(benefits_list, list):
                    all_benefits.extend(benefits_list)
            
            if all_benefits:
                benefit_counts = pd.Series(all_benefits).value_counts().head(5)
                for benefit, count in benefit_counts.items():
                    st.write(f"• {benefit} ({count}x)")
        
        with col2:
            st.subheader("⚠️ Main Challenges")
            all_challenges = []
            for challenges_list in df['challenges'].dropna():
                if isinstance(challenges_list, list):
                    all_challenges.extend(challenges_list)
            
            if all_challenges:
                challenge_counts = pd.Series(all_challenges).value_counts().head(5)
                for challenge, count in challenge_counts.items():
                    st.write(f"• {challenge} ({count}x)")
    
    with tab4:
        st.header("Trends & Insights")
        
        # Summary statistics
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if 'key_topics' in df.columns:
                total_topics = sum(len(topics) if isinstance(topics, list) else 0 
                                 for topics in df['key_topics'].dropna())
                st.metric("Total Topics Identified", total_topics)
        
        with col2:
            if 'initiatives' in df.columns:
                total_initiatives = sum(len(init) if isinstance(init, list) else 0 
                                      for init in df['initiatives'].dropna())
                st.metric("Initiatives Mentioned", total_initiatives)
        
        with col3:
            avg_summary_length = df['summary'].str.len().mean() if 'summary' in df.columns else 0
            st.metric("Avg Summary Length", f"{avg_summary_length:.0f} chars")
        
        # Recent insights
        st.subheader("🔍 Recent Insights")
        if len(df) > 0:
            latest_records = df.nlargest(3, 'processed_at' if 'processed_at' in df.columns else 'extracted_at')
            
            for _, record in latest_records.iterrows():
                with st.expander(f"📄 {record.get('title', 'Untitled')}"):
                    st.write(f"**Summary:** {record.get('summary', 'No summary available')}")
                    if 'source_url' in record:
                        st.write(f"**Source:** [{record['source_url']}]({record['source_url']})")
                    
                    if isinstance(record.get('key_topics'), list):
                        st.write(f"**Topics:** {', '.join(record['key_topics'])}")

    # Footer
    st.sidebar.markdown("---")
    st.sidebar.markdown("**🌱 Urban Farming Intelligence**")
    st.sidebar.markdown("Powered by GPT-4o & Supabase")

if __name__ == "__main__":
    main()