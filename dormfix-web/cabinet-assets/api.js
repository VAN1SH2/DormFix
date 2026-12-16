export class ApiError extends Error {
  constructor(status, detail) {
    const fallback = {
      401: "Проверьте телефон и пароль или войдите заново.",
      403: "У вас нет доступа к этому действию.",
      404: "Запись не найдена.",
      409: "Данные изменились. Обновите список и попробуйте снова.",
      413: "Фото слишком большие. Прикрепите до трёх файлов, до 8 МБ каждый.",
      415: "Выберите фото в формате JPG, PNG или WebP.",
      422: "Проверьте введённые данные.",
      503: "Сервис временно недоступен. Попробуйте позже.",
    };
    const fields = { login: "Телефон", phone: "Телефон", password: "Пароль", full_name: "ФИО", room_number: "Номер комнаты", specialization: "Специализация" };
    const errors = Array.isArray(detail) ? detail.map(({ loc, msg }) => {
      const field = fields[loc?.at(-1)];
      return field ? `${field} — проверьте значение` : msg;
    }).join(". ") : detail;
    super(typeof errors === "string" && errors ? errors : fallback[status] || "Не удалось выполнить запрос. Попробуйте снова.");
    this.status = status;
  }
}

export function query(values) {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value !== "" && value != null) params.set(name, value);
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : "";
}

export async function api(path, { token, method = "GET", body, signal, blob = false } = {}) {
  const headers = { Accept: blob ? "image/*" : "application/json" };
  const multipart = body instanceof FormData;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !multipart) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(path, {
      method, headers, signal, credentials: "omit", cache: "no-store",
      body: multipart ? body : JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Не удалось связаться с сервером. Проверьте подключение.");
  }

  if (response.status === 204) return null;
  if (response.ok && blob) return response.blob();
  const json = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, json?.detail);
  if (json === null) throw new Error("Сервер вернул неожиданный ответ. Попробуйте позже.");
  return json;
}
