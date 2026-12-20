"""Entirely fictional records, not affiliated with any real college."""
STUDENTS=[
 {"roll":"CS24001","name":"Aarav Demo","program":"B.Tech Computer Science","year":2,"semester":3,"section":"A","variant":0},
 {"roll":"CS24002","name":"Meera Demo","program":"B.Tech Computer Science","year":2,"semester":3,"section":"A","variant":1},
 {"roll":"CS24003","name":"Ishan Demo","program":"B.Tech Computer Science","year":2,"semester":3,"section":"B","variant":2},
]
COURSES={
 1:[("CS101","Programming Fundamentals"),("MA101","Engineering Mathematics I"),("PH101","Applied Physics"),("EN101","Communication Skills"),("EE101","Basic Electrical Engineering")],
 2:[("CS201","Object-Oriented Programming"),("MA201","Engineering Mathematics II"),("CS202","Computer Organization"),("CS203","Data Structures"),("HS201","Environmental Studies")],
 3:[("CS301","Database Management Systems"),("CS302","Operating Systems"),("CS303","Computer Networks"),("CS304","Software Engineering"),("MA301","Discrete Mathematics")],
}
def results(variant):
    for sem,subjects in COURSES.items():
        for i,(code,title) in enumerate(subjects):
            internal=19+((i*3+sem+variant*2)%11)
            external=44+((i*7+sem*3+variant*5)%26)
            total_classes=40+i*2
            attended=total_classes-(2+(i*2+variant+sem)%8)
            yield (sem,code,title,internal,external,attended,total_classes)
