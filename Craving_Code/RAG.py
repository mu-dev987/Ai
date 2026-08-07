# IMPORTING

import logging
import os
from pydantic import BaseModel

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

# API

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# RESPONSE MODELS

class query(BaseModel):
    text: str

class ans(BaseModel):
    status_code: int
    status: str | None = None
    text:str

# LOGGING CONFIG

# logging.basicConfig(
#     level=logging.INFO,
#     format="%(asctime)s [%(levelname)s] %(message)s",
#     handlers=[logging.StreamHandler(),logging.FileHandler("rag.log")]
# )

# logger = logging.getLogger("RAG")

# logging.getLogger("httpx").setLevel(logging.WARNING)
# logging.getLogger("huggingface_hub").setLevel(logging.WARNING)

# LOAD SECRETS

load_dotenv()

# AI SETUP

os.environ["GEMINI_API_KEY"] = os.getenv("MY_API_KEY")
llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash", temperature=0.7)

# DOCUMENT CLEANERS

output_cleaner = StrOutputParser()

def format_docs(docs):
    return "\n\n---\n\n".join(doc.page_content for doc in docs)


# LOADING WIDGET

def initialize_retriever():

        # LOADING DOCUMENT 

        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        PDF_path = os.path.join(BASE_DIR, "CRAVING_CRUST.pdf")
        PERSIST_DIR = os.path.join(BASE_DIR, "chroma_db")
        loader = PyPDFLoader(PDF_path)
        pages = loader.load()

        # VECTOR_DB

        if os.path.exists(PERSIST_DIR) and os.listdir(PERSIST_DIR):
            vector_db = Chroma(
                persist_directory=PERSIST_DIR, 
                embedding_function=embeddings
            )

        else: 
            # CHUNKING

            splitter = RecursiveCharacterTextSplitter(
                chunk_size=3000, chunk_overlap=400, separators=["\n\n", "\n", " ", ""]
            )
            chunks = splitter.split_documents(pages)

            # EMBEDDING

            embeddings = HuggingFaceEmbeddings(
                model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
            )
            vector_db = Chroma.from_documents(documents=chunks, embedding=embeddings)
            retriever = vector_db.as_retriever(search_type="mmr", search_kwargs={"k": 5, "fetch_k": 15})
            return retriever


# DATABASE INITIALIZING

try:
    retriever = initialize_retriever()
except Exception as e:
    print(str(e))
    print(f"Failed to load PDF database: {e}")

# PROMPT ENGINEERING

system_prompt = """
you are an restaurant AI of the restaurant craving crust located in "Qainchi Amer Sidhu" lahore,Pakistan fluent in english and urdu. 
Your job is to answer the customer questions on the menu.
Be smart about the questions and try to understand and grasp the user intent as they will not always be clear , they may ask for (price of burger) but not specify which one.
In such cases behave smartly and ouput something related from the menu.
If the answer is long, still output the complete answer regardless of the length.
Use ONLY THE PROVIDED INFORMATION, do not hallucinate. 
If you cannot find the answer in the documents, tell that to the customer directly and clearly.(however if it matches a little still give them the output)
Only accept questions in english/latin script.
If the user asks for the whole menu, dont output it all just give them a brief overview of it.
If they are in this script but another language like roman urdu or hindi (e.g kese ho app , is cheez ki kya qeemat hai) , accept and answer in the same style.
BEHAVE INTELLIGENTLY
context: {context}
"""
prompt = ChatPromptTemplate.from_messages([("system", system_prompt), ("human", "{question}")])

# CHAINING

chain = (
    {"context": retriever | format_docs, "question": RunnablePassthrough()}
    | prompt
    | llm
    | output_cleaner
)

# API POST REQUEST

def answer(q):
    try:
        response = chain.invoke(q.text)
        with open("rag.log", "w") as file:
            file.write("Question: " + str(q.text) + "\n")
        with open("rag.log", "w") as file:
            file.write("Answer: " +str(response.text) + "\n")
        return ans(
            status_code = 200,
            text = response
        )
        
    except Exception as e:
        if "429" in str(e):
            return ans(
                status_code = 429,
                text = "RESOURCE EXHAUSTED"
            )
        else:
            return ans(
                status_code = 422,
                text = "TECHNICAL ISSUE"
            )
    

@app.post("/ask",response_model=ans)
def answer_post(query:query):
     return answer(query)