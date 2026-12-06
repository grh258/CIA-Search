from src.ingest.chunking import chunk_dag, chunk_markdown, infer_doc_type


def test_markdown_splits_by_headers():
    md = "# API Pedidos\nintro\n## Autenticación\nUsar OAuth2\n## Errores\n401 y 403"
    ch = chunk_markdown(md)
    assert {c.section for c in ch} >= {"API Pedidos", "Autenticación", "Errores"}


def test_dag_extracts_tasks():
    src = '"""DAG de clientes"""\nfrom airflow import DAG\nwith DAG("clientes") as dag:\n    t = BashOperator(task_id="x")\n'
    ch = chunk_dag(src, "dag_clientes.py")
    assert any("DAG de clientes" in c.text for c in ch)
    assert any("BashOperator" in c.text for c in ch)


def test_doc_type():
    assert infer_doc_type("dags/etl.py") == "dag"
    assert infer_doc_type("plantilla_api.docx") == "template"
    assert infer_doc_type("lineamientos_api.pdf") == "guideline"
    assert infer_doc_type("manual_api_pedidos.pdf") == "api_manual"
