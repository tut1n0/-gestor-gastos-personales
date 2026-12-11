from flask import Flask, render_template, request, redirect, url_for
from conexion import conectar

app = Flask(__name__)


def obtener_gastos():
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)

        cursor.execute("SELECT * FROM gastos ORDER BY id DESC")
        gastos = cursor.fetchall()

        cursor.execute("SELECT COUNT(*) AS cantidad FROM gastos")
        cantidad_gastos = cursor.fetchone()["cantidad"]

        cursor.execute("SELECT SUM(importe) AS total FROM gastos")
        total = cursor.fetchone()["total"] or 0
        total_gastado = f"{float(total):,.0f}".replace(",", ".")

        cursor.execute("SELECT COUNT(DISTINCT categoria) AS cantidad FROM gastos")
        cantidad_categorias = cursor.fetchone()["cantidad"]

        return gastos, cantidad_gastos, total_gastado, cantidad_categorias
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


@app.route("/", methods=["GET", "POST"])
def inicio():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        categoria = request.form.get("categoria", "").strip()
        importe_raw = request.form.get("importe", "").strip()

        if not nombre or not categoria or not importe_raw:
            return redirect(url_for("inicio"))

        try:
            importe = float(importe_raw)
        except ValueError:
            return redirect(url_for("inicio"))

        if importe < 0:
            return redirect(url_for("inicio"))

        conexion = None
        cursor = None
        try:
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute(
                "INSERT INTO gastos (nombre, importe, categoria) VALUES (%s, %s, %s)",
                (nombre, importe, categoria),
            )
            conexion.commit()
        finally:
            if cursor is not None:
                cursor.close()
            if conexion is not None:
                conexion.close()

        return redirect(url_for("inicio"))

    try:
        gastos, cantidad_gastos, total_gastado, cantidad_categorias = obtener_gastos()
        return render_template(
            "index.html",
            gastos=gastos,
            cantidad_gastos=cantidad_gastos,
            total_gastado=total_gastado,
            cantidad_categorias=cantidad_categorias,
        )
    except Exception as error:
        print("Ocurrió un error:", error)
        return "Ocurrió un error al cargar los gastos.", 500


if __name__ == "__main__":
    app.run(debug=True)
