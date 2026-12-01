"""Things both pages share. Streamlit builds this once, for every visitor and every page."""
import os

import streamlit as st
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from backend import graph as support


# One graph for the whole app. Cases are saved in PostgreSQL (schema "langgraph"),
# so a report waiting for review is still there after Streamlit restarts.
@st.cache_resource
def get_graph():
    pool = ConnectionPool(
        make_conninfo(
            host=os.environ["DB_HOST"],
            port=os.environ["DB_PORT"],
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            options="-c search_path=langgraph",
        ),
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    saver = PostgresSaver(pool)
    saver.setup()   # creates LangGraph's tables in the langgraph schema the first time
    return support.build_graph(saver)
