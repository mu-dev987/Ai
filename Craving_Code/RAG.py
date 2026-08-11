# IMPORTING DEPENDENCIES

import os
import uuid
from datetime import datetime
from operator import itemgetter
from typing import Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from mysql.connector import pooling
from pydantic import BaseModel

from store import store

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
    id: Optional[str] = None


class ans(BaseModel):
    status_code: int
    text: str
    id: Optional[str] = None  #


# LOAD SECRETS

load_dotenv()

# AI SETUP

os.environ["GEMINI_API_KEY"] = os.getenv("YOUR_API_KEY")
llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash", temperature=0.7)


# CONNECTION POOL

conn_pool = pooling.MySQLConnectionPool(
    pool_name="rag_pool",
    pool_size=20,
    pool_reset_session=True,
    host=os.getenv("DB_HOST"),
    password=os.getenv("DB_PASSWORD"),
    user=os.getenv("DB_USER"),
    database=os.getenv("DATABASE2"),
)

# DOCUMENT CLEANERS

output_cleaner = StrOutputParser()


def format_docs(docs):
    return "\n\n---\n\n".join(doc.page_content for doc in docs)

# RETRIEVAL


def initialize_retriever():

    # LOADING DOCUMENT

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    PDF_path = os.path.join(BASE_DIR, "CRAVING_CRUST.pdf")
    loader = PyPDFLoader(PDF_path)
    pages = loader.load()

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
    retriever = vector_db.as_retriever(
        search_type="mmr", search_kwargs={"k": 5, "fetch_k": 15}
    )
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
You cannot place orders, tell the customer to use the order button but only when the custome explicitly states they want to order otherwise dont mention it.
BEHAVE INTELLIGENTLY
context: {context}
"""
prompt = ChatPromptTemplate.from_messages(
    [
        ("system", system_prompt),
        MessagesPlaceholder("history"),
        ("human", "{question}"),
    ]
)

# CHAINING


def session(session_id: str):
    if session_id not in store:
        store[session_id] = InMemoryChatMessageHistory()
    history = store[session_id]
    if len(history.messages) > 12:
        history.messages = history.messages[-12:]
    return store[session_id]


base_chain = (
    {
        "context": itemgetter("question") | retriever | format_docs,
        "question": itemgetter("question"),
        "history": itemgetter("history"),
    }
    | prompt
    | llm
    | output_cleaner
)

chain = RunnableWithMessageHistory(
    base_chain,
    get_session_history=session,
    input_messages_key="question",
    history_messages_key="history",
)


# API POST REQUEST


def answer(q):
    try:
        session_id = q.id or str(uuid.uuid4())
        response = chain.invoke(
            {"question": q.text}, config={"configurable": {"session_id": session_id}}
        )

        try:
            conn = conn_pool.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO question_answers (question, answer) VALUES (%s,%s)",
                (q.text, str(response)),
            )
            conn.commit()
        except Exception as e:
            print(e)
            pk_now = datetime.now(ZoneInfo("Asia/Karachi"))
            date = pk_now.strftime("%Y/%m/%d")
            time = pk_now.strftime("%H:%M:%S")
            with open("rag.log", "a") as file:
                file.write("ERROR: " + str(e) + "DATETIME" + date + time + "\n")
            try:
                conn.rollback()
            except Exception:
                pass
        finally:
                try:
                    cursor.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass

        return ans(status_code=200, text=response, id=session_id)

    except Exception as e:
        if "429" in str(e):
            raise HTTPException(status_code=429, detail="RESOURCE EXHAUSTED")
        print(e)
        raise HTTPException(status_code=422, detail="TECHNICAL ISSUE")


@app.post("/ask", response_model=ans)
def answer_post(query: query):
    return answer(query)


# GET REQUEST

@app.get("/debug/store")
def debug_store():
    return {sid: len(hist.messages) for sid, hist in store.items()}