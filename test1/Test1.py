import os, json
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

load_dotenv()
client = OpenAI(base_url=os.environ["LLM_BASE_URL"], api_key=os.environ["LLM_API_KEY"])

class SQLRespuesta(BaseModel):
    sql: str
    explicacion: str

esquema = """
Tabla alumnos(id, nombre, curso_id)
Tabla cursos(id, nombre)
"""

resp = client.chat.completions.create(
    model=os.environ["LLM_MODEL"],
    messages=[
        {"role": "system", "content": (
            "Eres un experto en MySQL. Responde SOLO con un JSON con las claves "
            "'sql' y 'explicacion'. Solo consultas SELECT.\n" + esquema)},
        {"role": "user", "content": "¿Cuántos alumnos hay por curso?"},
    ],
    response_format={"type": "json_object"},
    temperature=0,
)

datos = SQLRespuesta(**json.loads(resp.choices[0].message.content))
print(datos.sql)