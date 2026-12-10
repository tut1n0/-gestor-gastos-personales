from conexion import conectar


def mostrar_gastos():
    conexion = None
    cursor = None
    resultados = []

    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)

        cursor.execute("SELECT * FROM gastos")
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

        cursor.execute("SELECT SUM(importe) FROM gastos")

        resultado = cursor.fetchone()
        total = resultado[0]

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
        cursor = conexion.cursor(dictionary=True, buffered=True)

        cursor.execute("SELECT * FROM gastos WHERE id = %s", (id_buscado,))
        gasto = cursor.fetchone()

        if gasto is None:
            print("No existe un gasto con ese ID.")
            return
        while True:
            nombre = input("Ingrese el nuevo nombre: ").strip()
            if nombre:
                break
            print("Debe ingresar un nombre valido.")
        while True:
            try:
                importe = int(input("Ingrese el nuevo importe: "))
                if importe > 0:
                    break
                print("El importe debe ser mayor que cero.")
            except ValueError:
                print("Debe ingresar un numero valido.")
        while True:
            categoria = input("Ingrese la nueva categoria: ").strip().lower()
            if categoria:
                break  
            print("Debe ingresar una categoria valida.")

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

    categoria_buscada = input("Ingrese la categoria: ").strip().lower()

    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)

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
    while True:
        nombre = input("Ingrese el nombre del gasto: ").strip()
        if nombre:
            break
        print("Debe ingresar un nombre valido.")

    while True:
        try:
            importe = int(input("Ingrese el importe: "))
            if importe > 0:
                break
            print("El importe debe ser mayor que cero.")
        except ValueError:
            print("Debe ingresar un numero valido.")

    while True:
        categoria = input("Ingrese la categoria: ").strip().lower()
        if categoria:
            break
        print("Debe ingresar una categoria valida.")

    conexion = None
    cursor = None

    try:
        conexion = conectar()
        cursor = conexion.cursor()

        consulta = """
        INSERT INTO gastos (nombre, importe, categoria)
        VALUES (%s, %s, %s)
        """

        datos = (nombre, importe, categoria)

        cursor.execute(consulta, datos)
        conexion.commit()

        print("Gasto registrado correctamente.")

    except Exception as error:
        print("Ocurrio un error:", error)

    finally:
        if cursor is not None:
            cursor.close()

        if conexion is not None:
            conexion.close()
 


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
