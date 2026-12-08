-- Script MySQL de prueba: 3 tablas relacionadas con PK/FK y con un erro intencional
CREATE TABLE facultades (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE programas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    facultad_id INT NOT NULL,
    nombre VARCHAR(120) NOT NULL,
    creditos INT NOT NULL CHECK (creditos > 0),
    FOREIGN KEY (facultad_id) REFERENCES facultades(id)
) ENGINE=InnoDB;

CREATE TABLE estudiantes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    programa_id INT NOT NULL,
    nombre VARCHAR(120) NOT NULL,
    correo VARCHAR(120) NOT NULL,
    FOREIGN KEY (programa_id) REFERENCES programas(id)
    -- Error intencional: coma sobrante antes del cierre de paréntesis
    ,
) ENGINE=InnoDB;

SELECT f.nombre AS facultad, p.nombre AS programa, e.nombre AS estudiante
FROM facultades f
JOIN programas p ON f.id = p.facultad_id
JOIN estudiantes e ON p.id = e.programa_id;