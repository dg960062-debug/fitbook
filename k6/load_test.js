import http from "k6/http";
import { check, sleep } from "k6";
import { Counter } from "k6/metrics";

// Contadores personalizados para distinguir reservas aceptadas vs rechazadas por aforo completo
const bookingsCreated = new Counter("fitbook_k6_bookings_created");
const bookingsRejectedFull = new Counter("fitbook_k6_bookings_rejected_full");

// Permitir HTTP 409 (aforo completo / reserva duplicada) como respuesta de negocio esperada
http.setResponseCallback(http.expectedStatuses(200, 201, 303, 409));

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";

export const options = {
  stages: [
    { duration: "15s", target: 50 },   // Precalentamiento 07:59 h
    { duration: "30s", target: 200 },  // Pico apertura 08:00 h (200 VUs concurrentes)
    { duration: "45s", target: 200 },  // Carga sostenida en hora punta
    { duration: "15s", target: 0 },    // Descenso gradual
  ],
  thresholds: {
    http_req_duration: ["p(95)<500"],
    http_req_failed: ["rate<0.01"],
  },
};

export default function () {
  // 1. Registrar un usuario único por iteración/VU (o usar cookie de sesión)
  const uniqueId = `${__VU}_${__ITER}_${Date.now()}`;
  const email = `vu_${uniqueId}@fitbook.test`;
  const password = "LoadTestPassword123!";

  const regRes = http.post(
    `${BASE_URL}/register`,
    {
      email: email,
      full_name: `Atleta VU ${__VU}`,
      password: password,
    },
    { redirects: 0 }
  );

  check(regRes, {
    "registro devuelve 303 con cookie": (r) => r.status === 303,
  });

  // 2. Consultar catálogo general y filtrado por sede
  const catalogRes = http.get(`${BASE_URL}/`);
  check(catalogRes, {
    "catálogo responde 200": (r) => r.status === 200,
  });

  // Extraer IDs de clase disponibles desde el HTML
  const classMatches = [...catalogRes.body.matchAll(/\/classes\/(\d+)\/book/g)];
  if (classMatches.length > 0) {
    const picked = classMatches[Math.floor(Math.random() * classMatches.length)][1];
    const bookRes = http.post(`${BASE_URL}/classes/${picked}/book`);

    check(bookRes, {
      "reserva devuelve 201 o 409 sin errores 5xx": (r) =>
        r.status === 201 || r.status === 409,
    });

    if (bookRes.status === 201) {
      bookingsCreated.add(1);
    } else if (bookRes.status === 409) {
      bookingsRejectedFull.add(1);
    }
  }

  // 3. Verificar /health esporádicamente
  if (__ITER % 10 === 0) {
    const healthRes = http.get(`${BASE_URL}/health`);
    check(healthRes, {
      "health responde 200": (r) => r.status === 200,
    });
  }

  sleep(0.5);
}
