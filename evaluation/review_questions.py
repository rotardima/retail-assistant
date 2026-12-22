"""Synthetic checks of answerability. No assistant results are used to pick questions."""
import json,re,time,sys,random
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import httpx
from evaluation.make_questions import ROOT,GEN_URL,read,records,LABELS,PERSON,SKIP,clean
from backend.store import db

FLAGS=ROOT/"grades.jsonl"
FINAL=ROOT/"bank.jsonl"
RISK=re.compile(r'пострадав|дыхани|медицинск\w* манипул|рвот|ушиб|перелом|опасн\w* веществ|обморож|дезинфекц|ожог|пульс|ранени|жгут|иммобилиз|йод|тушени[ея]|ингал|кислот|угроз\w* жизни|реаним|кров[ьи]|рецепт лекар|нашатыр|таблетк|обморок|нашатыр',re.I)
BAD=re.compile(r'^[\d№]|по сравнению с регламент|согласно evidence|ответ[\s:]|именно согласно|\bтекст[ае]?\b|в данном|в указанном|^вопрос|в эт(?:ой|ом) (?:цитат|инструкц|документ)|\bпункт[аеу]?\s+\d|[а-яё][A-Za-z]{2,}|^.{0,8}\.\s+\d',re.I)
PROMPT="""Строгая проверка теста. Дан единственный факт из регламента и вопрос. Выведи 1, если вопрос нормальный, из факта однозначно следует полный ответ и не требуется другая информация. Выведи 0, если вопрос плохо сформулирован, путает условие со следствием, запрашивает неизвестные данные, содержит ответ, просит обосновать неуказанную причину или добавляет неописанное условие. Цифры процентов и времени не взаимозаменяемы. Фразы о теме документа и названии РЦ допустимы.
Факт: При поломке диспенсера для пленки используется ручной способ отрыва.
Вопрос: Что делать, если при поломке диспенсера ручной способ отрыва не работает?
Оценка: 0
Факт: На тестирование системы выделено 5 рабочих дней.
Вопрос: Какой срок отведен на тестирование системы?
Оценка: 1
Факт: Свободны от посторонних предметов 100% проходов.
Вопрос: Какая ширина зон проходов должна быть свободна от посторонних предметов при генеральной уборке?
Оценка: 0
Факт: Согласование цветовой гаммы и материалов с отделом закупок.
Вопрос: Какие данные необходимы для согласования цветовой гаммы с отделом закупок?
Оценка: 0
Факт: | Мастер смены | Организация рабочего процесса, проверка комплектности грузов. |
Вопрос: Кто отвечает за организацию рабочего процесса и проверку комплектности грузов на складе?
Оценка: 1
Факт: В случае сбоя система автоматически переключает задачу на старшего кассира.
Вопрос: Что произойдет с задачей при сбое системы?
Оценка: 1
Факт: Вернуть заявку исполнителю на доработку в течение 3 дней.
Вопрос: Сколько дней возврат задания на доработку без права повторного согласования?
Оценка: 0
"""

def complete(client,prompt,length=1,grammar=None,seed=1):
    body=dict(prompt=prompt,n_predict=length,temperature=0 if grammar else .22,seed=seed,
              stop=["<|im_end|>","\n","?"],stream=False,cache_prompt=True)
    if grammar:body["grammar"]=grammar
    res=client.post(GEN_URL,json=body)
    res.raise_for_status()
    obj=res.json()
    return obj["content"]+("?" if obj.get('stopping_word')=="?" else "")

def valid(client,quote,q):
    if RISK.search(quote+' '+q) or BAD.search(q) or not re.match(r'^(?:Кто|Ка[кч]|Ч[те]|За |В |Где|Когда|Сколько|На |По |При |До |Через |В течение |Какую|Нужно |Допускается |Можно |С |Обязан |Куда|У кого|От |Кому|Чем |Если |Почему |Должен |Требуется |Возможно |Может |Каким|С какой|Куда |После |Разрешается |О чем|О чём)',q):return 0
    raw="<|im_start|>system\n"+PROMPT+"<|im_end|>\n<|im_start|>user\nФакт: "+quote+"\nВопрос: "+q+"<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nОценка: "
    return int(complete(client,raw,grammar='root ::= [01]').strip())

def evaluate():
    done=set(v['id'] for v in read(FLAGS))
    raw=read()
    todo=[r for r in raw if r["id"] not in done]
    t=time.monotonic()
    with httpx.Client(timeout=120,trust_env=False) as client,FLAGS.open("a",encoding="utf-8") as file:
        def score(r):
            return dict(id=r['id'],grade=valid(client,r["evidence"],r["question"]))
        with ThreadPoolExecutor(9) as pool:
            n=0
            for i,res in enumerate(pool.map(score,todo),1):
                file.write(json.dumps(res)+"\n")
                file.flush()
                n+=res["grade"]
                if i%100==0 or i==len(todo):print(i,n,"accepted",round(time.monotonic()-t,1),"s",flush=True)

if __name__=="__main__":evaluate()
