from flask import Flask, render_template
from conexion import conectar
app = Flask(__name__)


@app.route("/")
def inicio():
    conexion = None
    cursor = None

    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)

        cursor.execute("SELECT * FROM gastos")
        gastos = cursor.fetchall()
        cursor.execute("SELECT COUNT(*) AS cantidad FROM gastos")
        cantidad_gastos = cursor.fetchone()["cantidad"]
        cursor.execute("SELECT SUM(importe) AS total FROM gastos")
        total_gastado = cursor.fetchone()["total"] or 0
        cursor.execute("SELECT COUNT(DISTINCT categoria) AS cantidad FROM gastos")
        cantidad_categorias = cursor.fetchone()["cantidad"]
        return render_template("index.html", gastos=gastos, cantidad_gastos=cantidad_gastos, total_gastado=total_gastado, cantidad_categorias=cantidad_categorias)

    except Exception as error:
        print("Ocurrió un error:", error)
        return "Ocurrió un error al cargar los gastos."

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()


if __name__ == "__main__":
    app.run(debug=True)