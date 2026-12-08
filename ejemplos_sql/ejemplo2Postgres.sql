-- Script PostgreSQL de prueba: 3 tablas relacionadas con PK/FK y error intencional
CREATE TABLE almacenes (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    ciudad VARCHAR(80) NOT NULL
);

CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    almacen_id INT NOT NULL REFERENCES almacenes(id),
    nombre VARCHAR(120) NOT NULL,
    precio NUMERIC(10,2) NOT NULL CHECK (precio > 0)
);

CREATE TABLE envios (
    id SERIAL PRIMARY KEY,
    producto_id INT NOT NULL REFERENCES productos(id),
    destinatario VARCHAR(120) NOT NULL,
    cantidad INT NOT NULL CHECK (cantidad > 0)
    -- Error intencional: falta coma arriba y sobra un paréntesis abajo
    estado VARCHAR(30) DEFAULT 'EN_TRANSITO'
));

SELECT a.ciudad, p.nombre AS producto, e.destinatario, e.cantidad, e.estado
FROM almacenes a
JOIN productos p ON a.id = p.almacen_id
JOIN envios e ON p.id = e.producto_id;