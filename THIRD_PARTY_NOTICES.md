# Сторонние материалы и лицензии

## База вопросов — WWBM RU API (MIT)

Вопросы викторины взяты из открытого проекта
[VladDyshlyuk/wwbm-ru-API](https://github.com/VladDyshlyuk/wwbm-ru-API)
(закреплённый коммит `4123dc9ea5ba625e56db9729a57771cf71bbccf8`) и приведены к единому
формату скриптом `scripts/fetch_questions.py`. Файл `data/questions.json` является
производной работой от этого источника.

Атрибуция также показана в приложении на главном экране и на экране результата.

```
MIT License

Copyright (c) 2022 Vlad Dyshlyuk

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Шрифты — SIL Open Font License 1.1

В `web/assets/fonts/` лежат сжатые (woff2) кириллические и латинские подмножества шрифтов
из коллекции Google Fonts:

- **Manrope** — дизайнер Mikhail Sharanda;
- **Unbounded** — дизайнер NaN.

Оба шрифта распространяются по лицензии
[SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/).

## Telegram WebApp

`web/index.html` подключает официальный скрипт `telegram-web-app.js` с `telegram.org`.
Он используется только для интеграции с клиентом Telegram (тема, кнопка «Назад», тактильный
отклик, шаринг) и не входит в репозиторий.
