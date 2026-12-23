# Contributing to guarded-auto-skills

[Русский — ниже](#участие-в-guarded-auto-skills)

## How to propose a change

1. Open an issue first for anything larger than a typo: a bug, a false stop (a safe command was blocked), a
   missed dangerous command, or a new skill. Use the matching issue template.
2. Fork the repository, create a branch, make the change. Keep one change per pull request.
3. Add or update a test for any change to a hook or the report. For a guard rule, add the command to the frozen
   sets in `plugin/tests/data/` (a dangerous form that must be denied, or a safe look-alike that must stay silent).
4. Open a pull request with the template filled in.

## Checks a pull request must pass

Run them locally before opening the pull request; they are run again before merge.

```bash
cd plugin && python3 -B -m unittest discover -s tests -v
```

The suite must pass on Python 3.11 or later with no third-party packages.

```bash
claude plugin validate --strict ./plugin
claude plugin validate --strict .
```

Static checks, run by the maintainer before merge (a pull request that fails one is not merged):

- the plugin imports only the Python standard library and its own modules; no network or model modules;
- no personal strings, e-mail addresses, home directories or machine-specific temporary paths in any file;
- files under `plugin/hooks/guard/` are not changed through pull requests; propose a change to the guard in an
  issue, not as an edit of those files.

## Developer Certificate of Origin (DCO)

Every commit must carry a `Signed-off-by` line with your real name and e-mail. Add it with:

```bash
git commit -s
```

By signing off you certify the Developer Certificate of Origin, version 1.1: https://developercertificate.org.
Pull requests with unsigned commits are not merged; `git commit --amend -s` or `git rebase --signoff` fixes them.

## Copyright of contributions

You keep the copyright of the parts you write. By submitting a contribution you license it under the Apache
License, Version 2.0, as section 5 of the license says ("Submission of Contributions"). The project as a whole
stays under the same license; the copyright notice of the project is in `NOTICE`.

## Credits

When your first pull request is merged, add yourself to `CONTRIBUTORS.md` in the same or a follow-up pull
request: your name or handle, and a short list of what you contributed (rule, skill, test, fix, documentation).

---

# Участие в guarded-auto-skills

## Как предложить изменение

1. Для всего, что больше опечатки, сначала откройте issue: ошибка, ложная остановка (безопасную команду
   заблокировали), пропущенная опасная команда, новый навык. Используйте подходящий шаблон.
2. Сделайте форк, создайте ветку, внесите изменение. Один pull request — одно изменение.
3. Любое изменение хука или отчёта сопровождается тестом. Для правила guard добавьте команду в замороженные
   наборы `plugin/tests/data/` (опасную форму, которую нужно запретить, или безопасный двойник, на котором guard
   должен молчать).
4. Откройте pull request и заполните шаблон.

## Обязательные проверки

Запустите их у себя до pull request; перед слиянием они запускаются снова.

```bash
cd plugin && python3 -B -m unittest discover -s tests -v
```

Набор тестов должен проходить на Python 3.11 и новее без сторонних пакетов.

```bash
claude plugin validate --strict ./plugin
claude plugin validate --strict .
```

Статические проверки перед слиянием выполняет владелец (pull request, не прошедший любую из них, не сливается):

- плагин импортирует только стандартную библиотеку Python и собственные модули; модулей сети и моделей нет;
- ни в одном файле нет личных строк, адресов почты, домашних каталогов и временных путей конкретной машины;
- файлы в `plugin/hooks/guard/` через pull request не меняются; изменение защиты предлагайте в issue, а не правкой
  этих файлов.

## Developer Certificate of Origin (DCO)

Каждый коммит должен содержать строку `Signed-off-by` с вашим настоящим именем и почтой:

```bash
git commit -s
```

Подписывая коммит, вы подтверждаете Developer Certificate of Origin, версия 1.1: https://developercertificate.org.
Pull request с неподписанными коммитами не сливается; исправить — `git commit --amend -s` или
`git rebase --signoff`.

## Авторское право на вклад

Авторское право на написанные вами части остаётся за вами. Отправляя вклад, вы передаёте его под лицензией Apache
License, Version 2.0, как сказано в разделе 5 лицензии («Submission of Contributions»). Проект в целом остаётся под
той же лицензией; уведомление об авторском праве проекта — в `NOTICE`.

## Упоминание участников

Когда первый ваш pull request слит, добавьте себя в `CONTRIBUTORS.md` в том же или следующем pull request: имя или
ник и короткий перечень того, что вы сделали (правило, навык, тест, исправление, документация).
