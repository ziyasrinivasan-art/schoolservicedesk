import os
from datetime import date, datetime, time
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, abort
from dotenv import load_dotenv
import psycopg
from psycopg import Error
from psycopg.rows import dict_row

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'development-only-change-me')
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

def db():
    return psycopg.connect(host=os.getenv('POSTGRES_HOST','127.0.0.1'),port=int(os.getenv('POSTGRES_PORT','5432')),
        user=os.getenv('POSTGRES_USER','school_service_desk_app'),password=os.getenv('POSTGRES_PASSWORD',''),
        dbname=os.getenv('POSTGRES_DATABASE','school_service_desk'),row_factory=dict_row)

def query(sql, args=(), one=False):
    cn=db()
    try:
        cur=cn.cursor(); cur.execute(sql,args)
        return cur.fetchone() if one else cur.fetchall()
    finally: cn.close()

def validate(data):
    teacher=data.get('teacher','').strip(); grade=data.get('grade_section','').strip()
    if not teacher or len(teacher)>120 or not grade or len(grade)>80: raise ValueError('Enter a valid teacher name and grade/section.')
    try:
        fid=int(data.get('facility','')); students=int(data.get('students',''))
        day=date.fromisoformat(data.get('date',''))
        start=time.fromisoformat(data.get('start_time','')); end=time.fromisoformat(data.get('end_time',''))
    except (ValueError,TypeError): raise ValueError('Select a laboratory, valid date, student count and times.')
    if students<1 or students>500: raise ValueError('Number of students must be between 1 and 500.')
    if start>=end: raise ValueError('End time must be later than start time.')
    if datetime.combine(day,start)<datetime.now(): raise ValueError('Bookings must start in the future.')
    return teacher,grade,fid,day,students,start,end

@app.get('/')
def home():
    facilities=query('SELECT * FROM facilities ORDER BY id')
    bookings=query('''SELECT b.*,f.name AS facility_name FROM bookings b JOIN facilities f ON f.id=b.facility_id
        ORDER BY b.id DESC LIMIT 30''')
    return render_template('index.html',facilities=facilities,bookings=bookings,today=date.today().isoformat())

@app.get('/availability')
def availability():
    try:
        fid=int(request.args.get('facility','')); day=date.fromisoformat(request.args.get('date',''))
        start=time.fromisoformat(request.args.get('start_time','')); end=time.fromisoformat(request.args.get('end_time',''))
        exclude_id=request.args.get('exclude_booking_id')
        exclude_id=int(exclude_id) if exclude_id else None
        if exclude_id is not None and exclude_id < 1: raise ValueError()
        if start>=end or datetime.combine(day,start)<datetime.now(): raise ValueError()
    except (ValueError,TypeError): return jsonify(available=False,message='Enter a future date and valid time range.'),400
    sql='''SELECT b.start_time,b.end_time FROM bookings b WHERE b.facility_id=%s AND b.booking_date=%s
        AND b.status IN ('Pending','Approved') AND b.start_time < %s AND b.end_time > %s'''
    args=(fid,day,end,start)
    if exclude_id is not None:
        sql+=' AND b.id<>%s'
        args+=(exclude_id,)
    conflict=query(sql+' LIMIT 1',args,True)
    if conflict: return jsonify(available=False,message=f"Lab unavailable: already booked from {conflict['start_time']} to {conflict['end_time']}.")
    return jsonify(available=True,message='Lab is available for this time slot.')

@app.post('/book')
def book():
    try: teacher,grade,fid,day,students,start,end=validate(request.form)
    except ValueError as exc:
        flash(str(exc),'error'); return redirect(url_for('home')+'#booking')
    cn=db()
    try:
        cur=cn.cursor()
        # Lock the facility row to serialize bookings for this lab, preventing simultaneous double booking.
        cur.execute('SELECT id,name FROM facilities WHERE id=%s FOR UPDATE',(fid,))
        facility=cur.fetchone()
        if not facility: raise ValueError('Please select a valid laboratory.')
        cur.execute('''SELECT start_time,end_time FROM bookings WHERE facility_id=%s AND booking_date=%s
            AND status IN ('Pending','Approved') AND start_time < %s AND end_time > %s LIMIT 1''',(fid,day,end,start))
        conflict=cur.fetchone()
        if conflict:
            cn.rollback(); flash(f"{facility['name']} is already booked from {conflict['start_time']} to {conflict['end_time']}. Choose another time.",'error')
            return redirect(url_for('home')+'#booking')
        cur.execute('''INSERT INTO bookings (teacher_name,grade_section,facility_id,booking_date,students,start_time,end_time)
            VALUES (%s,%s,%s,%s,%s,%s,%s)''',(teacher,grade,fid,day,students,start,end))
        cn.commit(); flash('Booking submitted successfully! Your reservation is pending.','success')
        return redirect(url_for('home')+'#recent-bookings')
    except ValueError as exc:
        cn.rollback(); flash(str(exc),'error')
    except Error:
        cn.rollback(); app.logger.exception('Booking database error'); flash('Database error. Please try again.','error')
    finally: cn.close()
    return redirect(url_for('home')+'#booking')

# Edit and cancel are demo operations. For real deployment, add teacher authentication and ownership checks.
@app.post('/booking/<int:booking_id>/edit')
def edit_booking(booking_id):
    try: teacher,grade,fid,day,students,start,end=validate(request.form)
    except ValueError as exc:
        flash(str(exc),'error'); return redirect(url_for('home')+'#recent-bookings')
    cn=db()
    try:
        cur=cn.cursor()
        cur.execute('SELECT id FROM facilities WHERE id=%s FOR UPDATE',(fid,))
        if not cur.fetchone(): raise ValueError('Invalid laboratory.')
        cur.execute('SELECT id,status FROM bookings WHERE id=%s FOR UPDATE',(booking_id,))
        existing=cur.fetchone()
        if not existing or existing['status']=='Cancelled': raise ValueError('Booking cannot be edited.')
        cur.execute('''SELECT id FROM bookings WHERE facility_id=%s AND booking_date=%s AND id<>%s
            AND status IN ('Pending','Approved') AND start_time<%s AND end_time>%s LIMIT 1''',(fid,day,booking_id,end,start))
        if cur.fetchone(): raise ValueError('Lab is already booked during that time. Update not saved.')
        cur.execute('''UPDATE bookings SET teacher_name=%s,grade_section=%s,facility_id=%s,booking_date=%s,
            students=%s,start_time=%s,end_time=%s,status='Pending' WHERE id=%s''',(teacher,grade,fid,day,students,start,end,booking_id))
        cn.commit(); flash('Booking updated. Status reset to Pending.','success')
    except ValueError as exc: cn.rollback(); flash(str(exc),'error')
    except Error: cn.rollback(); app.logger.exception('Edit failed'); flash('Unable to update booking.','error')
    finally: cn.close()
    return redirect(url_for('home')+'#recent-bookings')

@app.post('/booking/<int:booking_id>/cancel')
def cancel_booking(booking_id):
    cn=db()
    try:
        cur=cn.cursor(); cur.execute("UPDATE bookings SET status='Cancelled' WHERE id=%s AND status IN ('Pending','Approved')",(booking_id,))
        cn.commit(); flash('Booking cancelled.' if cur.rowcount else 'Booking not found or already inactive.','success')
    except Error: cn.rollback(); flash('Unable to cancel booking.','error')
    finally: cn.close()
    return redirect(url_for('home')+'#recent-bookings')

if __name__=='__main__': app.run(debug=os.getenv('FLASK_DEBUG')=='1')
