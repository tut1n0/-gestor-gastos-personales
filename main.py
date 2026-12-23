from decimal import Decimal, InvalidOperation
from datetime import date

from conexion import conectar


def _pedir_importe():
    while True:
        try:
            importe = Decimal(input("Ingrese el importe: ").strip())
            if importe.is_finite() and importe > 0:
                return importe.quantize(Decimal("0.01"))
            print("El importe debe ser mayor que cero.")
        except (InvalidOperation, ValueError):
            print("Debe ingresar un numero valido.")


def _pedir_texto(mensaje):
    while True:
        valor = input(mensaje).strip()
        if valor:
            return valor
        print("Debe ingresar un valor valido.")


def _pedir_tipo_gasto():
    while True:
        tipo = input("Tipo de gasto (necesario/innecesario): ").strip().lower()
        if tipo in ("necesario", "innecesario"):
            return tipo
        print("Ingrese 'necesario' o 'innecesario'.")


def _pedir_fecha():
    while True:
        valor = input("Fecha (YYYY-MM-DD, vacio para hoy): ").strip()
        if not valor:
            return date.today()
        try:
            return date.fromisoformat(valor)
        except ValueError:
            print("Debe ingresar una fecha valida en formato YYYY-MM-DD.")


def mostrar_gastos():
    conexion = None
    cursor = None
    resultados = []

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        cursor.execute("SELECT id, nombre, importe, categoria FROM gastos ORDER BY id")
        resultados = cursor.fetchall()

        if len(resultados) == 0:
            print("No hay gastos registrados.")

        for gasto in resultados:
            print("ID:", gasto["id"])
            print("Nombre:", gasto["nombre"])
            print("Importe:", gasto["importe"])
            print("Categoria:", gasto["categoria"])
            print("---------------------")

    except Exception as error:
        print("Ocurrio un error:", error)
        return None

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()

    return len(resultados)


def calcular_total():
    conexion = None
    cursor = None
    total = 0

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        cursor.execute("SELECT SUM(importe) AS total FROM gastos")

        resultado = cursor.fetchone()
        total = resultado["total"] if resultado else 0

        if total is None:
            total = 0

    except Exception as error:
        print("Ocurrio un error:", error)
        return None

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()

    return total


def eliminar_gasto():
    cantidad = mostrar_gastos()

    if cantidad is None:
        return

    if cantidad == 0:
        print("No hay gastos registrados")
        return

    while True:
        try:
            id_buscado = int(input("Ingrese el ID del gasto que desea eliminar: "))
            if id_buscado > 0:
                break
            print("El ID debe ser mayor que cero.")
        except ValueError:
            print("Debe ingresar un numero valido.")

    conexion = None
    cursor = None

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        consulta = "DELETE FROM gastos WHERE id = %s"
        datos = (id_buscado,)

        cursor.execute(consulta, datos)
        conexion.commit()

        if cursor.rowcount > 0:
            print("Gasto eliminado correctamente.")
        else:
            print("No existe un gasto con ese ID.")

    except Exception as error:
        print("Ocurrio un error:", error)

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()


def editar_gasto():
    cantidad = mostrar_gastos()

    if cantidad is None:
        return

    if cantidad == 0:
        print("No hay gastos registrados.")
        return

    while True:
        try:
            id_buscado = int(input("Ingrese el ID del gasto que desea editar: "))

            if id_buscado > 0:
                break
            print("El ID debe ser mayor que cero.")
        except ValueError:
            print("Debe ingresar un numero valido.")
    conexion = None
    cursor = None

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        cursor.execute("SELECT * FROM gastos WHERE id = %s", (id_buscado,))
        gasto = cursor.fetchone()

        if gasto is None:
            print("No existe un gasto con ese ID.")
            return

        nombre = _pedir_texto("Ingrese el nuevo nombre: ")
        importe = _pedir_importe()
        categoria = _pedir_texto("Ingrese la nueva categoria: ")

        consulta = """
            UPDATE gastos
            SET nombre = %s, importe = %s, categoria = %s
            WHERE id = %s
        """

        datos = (nombre, importe, categoria, id_buscado)

        cursor.execute(consulta, datos)
        conexion.commit()

        if cursor.rowcount > 0:
            print("Gasto actualizado correctamente.")
        else:
            print("No se realizaron cambios.")

    except Exception as error:
        print("Ocurrio un error:", error)

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()


def consultar_categoria():
    conexion = None
    cursor = None

    categoria_buscada = input("Ingrese la categoria: ").strip()

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        consulta = """
        SELECT * FROM gastos
        WHERE categoria = %s
        """

        datos = (categoria_buscada,)
        cursor.execute(consulta, datos)
        resultados = cursor.fetchall()

        if not resultados:
            print("No se encontraron gastos en esa categoria")
        else:
            for gasto in resultados:
                print("ID:", gasto["id"])
                print("Nombre:", gasto["nombre"])
                print("Importe:", gasto["importe"])
                print("Categoria:", gasto["categoria"])
                print("---------------------")

    except Exception as error:
        print("Ocurrio un error:", error)

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()


def registrar_gasto():
    nombre = _pedir_texto("Ingrese el nombre del gasto: ")
    importe = _pedir_importe()
    categoria = _pedir_texto("Ingrese la categoria: ")
    tipo_gasto = _pedir_tipo_gasto()
    fecha = _pedir_fecha()

    conexion = None
    cursor = None

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        consulta = """
        INSERT INTO gastos (nombre, importe, categoria, tipo_gasto, fecha)
        VALUES (%s, %s, %s, %s, %s)
        """

        datos = (nombre, importe, categoria, tipo_gasto, fecha)

        cursor.execute(consulta, datos)
        conexion.commit()

        print("Gasto registrado correctamente.")
        print("Nota: los gastos de la CLI quedan sin usuario_id y no se muestran en la web hasta asignarlos.")

    except Exception as error:
        print("Ocurrio un error:", error)

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()


def main():
    while True:
        print("================================")
        print("    GESTOR DE GASTOS PERSONALES")
        print("================================")
        print("1. Registrar gasto")
        print("2. Mostrar gastos")
        print("3. Calcular total gastado")
        print("4. Consultar por categoria")
        print("5. Eliminar gasto")
        print("6. Editar gasto")
        print("7. Salir")

        opcion = input("Seleccione una opcion: ").strip()

        if opcion == "1":
            registrar_gasto()
        elif opcion == "2":
            mostrar_gastos()
        elif opcion == "3":
            total = calcular_total()
            if total is not None:
                print("El total gastado es: $", total)
        elif opcion == "4":
            consultar_categoria()
        elif opcion == "5":
            eliminar_gasto()
        elif opcion == "6":
            editar_gasto()
        elif opcion == "7":
            print("Gracias por utilizar el programa.")
            break
        else:
            print("Opcion no valida.")


if __name__ == "__main__":
    main()
