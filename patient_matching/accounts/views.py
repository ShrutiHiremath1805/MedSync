from django.shortcuts import render, redirect
from django.db import connection
from django.contrib.auth.hashers import check_password, make_password
from .models import Hospital
import psycopg2
import pandas as pd
import csv
import io
from psycopg2.extras import execute_values
from django.contrib import messages
from .column_classifier import predict_column_type  # Your helper for column classification


def login_view(request):
    error_message = None

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()

        # Query PostgreSQL table MedSync_Auth
        with connection.cursor() as cursor:
            cursor.execute("SELECT password FROM public.\"MedSync_Auth\" WHERE username = %s", [username])
            result = cursor.fetchone()

        if result:
            stored_password = result[0]  # Extract stored password

            if check_password(password.strip(), stored_password.strip()):  # Direct comparison (if passwords are stored as plain text)
                request.session['username'] = username  # Store in session
                return redirect('home')
            else:
                error_message = f"Error 102: Passwords don't match.\nEntered: {password}\nStored: {stored_password}"
        else:
            error_message = "Error 101: Invalid username or password."

    return render(request, 'accounts/login.html', {'error': error_message})

def home_view(request):
    if 'username' not in request.session:
        return redirect('login')
    return render(request, 'accounts/home.html', {'username': request.session['username']})

def logout_view(request):
    request.session.flush()  # Clear session
    return redirect('login')

def table_view(request):
    if request.method == 'POST':
        view_table = request.POST.get('view_table', '').strip()

        if not view_table:
            return render(request, 'accounts/viewtable.html', {
                'error': "Error 105: Table does not exist or was not specified."
            })

        # Check if the exact table name exists (quoted to preserve case)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT table_name FROM information_schema.tables 
                WHERE table_schema = 'public'
            """)
            all_tables = [row[0] for row in cursor.fetchall()]

        if view_table not in all_tables:
            return render(request, 'accounts/data.html', {
                    'error1': f"Error: {view_table} not found in database!"
                })

        try:
            with connection.cursor() as cursor:
                # Fetch rows
                cursor.execute(f'SELECT * FROM public."{view_table}"')
                table_data = cursor.fetchall()

                # Fetch column names
                cursor.execute("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                """, [view_table])
                column_names = [row[0] for row in cursor.fetchall()]
        except Exception as e:
            return render(request, 'accounts/viewtable.html', {
                'error': f"Error 500: Could not load table '{view_table}'. Details: {str(e)}"
            })

        return render(request, 'accounts/viewtable.html', {
            'table_data': table_data,
            'column_names': column_names,
            'view_table': view_table
        })

    return render(request, 'accounts/viewtable.html', {
        'error': "Use the form to submit a table name."
    })

def data_view(request):
    if 'username' not in request.session:
        return redirect('login')

    if request.method == 'POST':
        new_table = request.POST.get('new_table', '').strip()
        existing_table = request.POST.get('existing_table', '').strip()
        view_table = request.POST.get('view_table', '').strip()

        # 1. View Table
        if view_table:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables 
                        WHERE table_schema = 'public' AND table_name = %s
                    )
                """, [view_table])
                table_exists = cursor.fetchone()[0]

            if table_exists:
                with connection.cursor() as cursor:
                    cursor.execute(f'SELECT * FROM public."{view_table}"')
                    table_data = cursor.fetchall()

                    cursor.execute("""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = %s
                    """, [view_table])
                    column_names = [row[0] for row in cursor.fetchall()]

                return render(request, 'accounts/viewtable.html', {
                    'table_data': table_data,
                    'column_names': column_names,
                    'view_table': view_table
                })

            return render(request, 'accounts/data.html', {
                'error': f"Error 105: Table '{view_table}' does not exist."
            })

        # 2. New Table Upload
        elif new_table:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables 
                        WHERE table_name = %s
                    )
                """, [new_table])
                exists = cursor.fetchone()[0]

            if exists:
                return render(request, 'accounts/data.html', {
                    'error': "Error 103: Table with this name already exists."
                })

            if 'new_csv' in request.FILES:
                new_csv = request.FILES['new_csv']
                df = pd.read_csv(new_csv)

                if 'patient_admitDate' in df.columns:
                    df['patient_admitDate'] = pd.to_datetime(df['patient_admitDate'], errors='coerce')

                df.drop_duplicates(inplace=True)

                grouping_cols = ['patient_name']
                column_names_primary = [col for col in df.columns if col not in grouping_cols]

                health_related, personal = [], []

                for col in column_names_primary:
                    result = predict_column_type(col) # Prediction function
                    (health_related if result == "health_related" else personal).append(col)

                grouped = df.groupby('patient_name')
                result_rows = []

                for name, group in grouped:
                    group_sorted = group.sort_values(by='patient_admitDate', ascending=True) if 'patient_admitDate' in group.columns else group
                    latest = group_sorted.iloc[-1]
                    row = {'patient_name': name}

                    for col in personal:
                        if col in group_sorted.columns:
                            row[col] = latest[col]

                    for col in health_related:
                        if col in group_sorted.columns:
                            merged_vals = group_sorted[col].dropna().astype(str)
                            merged_set = set()
                            for val in merged_vals:
                                split_vals = [v.strip() for v in val.split(',')]
                                for item in split_vals:
                                    if item.lower() != 'null' and item:
                                        merged_set.add(item)
                            row[col] = ', '.join(sorted(merged_set))

                    result_rows.append(row)

                df_cleaned = pd.DataFrame(result_rows)
                df_cleaned.dropna(inplace=True)

                cleaned_csv_path = f"C:/Users/ruthv/Downloads/{new_table}_cleaned.csv"
                df_cleaned.to_csv(cleaned_csv_path, index=False)

                headers = list(df_cleaned.columns)
                create_query = f'CREATE TABLE public."{new_table}" (' + ", ".join([f'"{col}" TEXT' for col in headers]) + ");"
                with connection.cursor() as cursor:
                    cursor.execute(create_query)

                data_tuples = [tuple(row) for row in df_cleaned.itertuples(index=False, name=None)]
                if data_tuples:
                    with connection.cursor() as cursor:
                        insert_query = f'''
                        INSERT INTO public."{new_table}" 
                        ({', '.join(f'"{col}"' for col in headers)}) 
                        VALUES %s
                        '''
                        execute_values(cursor, insert_query, data_tuples)

                return render(request, 'accounts/data.html', {
                    'message': "Data cleaned and uploaded successfully!"
                })

        # 3. Existing Table Update
        elif existing_table:
            if 'existing_csv' in request.FILES:
                existing_csv = request.FILES['existing_csv']
                df_new = pd.read_csv(existing_csv)

                with connection.cursor() as cursor:
                    cursor.execute("""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_name = %s
                    """, [existing_table])
                    existing_columns = [row[0] for row in cursor.fetchall()]

                new_columns = list(df_new.columns)

                if set(new_columns) != set(existing_columns):
                    messages.error(request, "Error 104: Column names do not match the existing table.")
                    return redirect('data')

                with connection.cursor() as cursor:
                    cursor.execute(f'SELECT * FROM public."{existing_table}"')
                    existing_data = cursor.fetchall()

                df_existing = pd.DataFrame(existing_data, columns=existing_columns)
                df_combined = pd.concat([df_existing, df_new], ignore_index=True)

                if 'patient_admitDate' in df_combined.columns:
                    df_combined['patient_admitDate'] = pd.to_datetime(df_combined['patient_admitDate'], errors='coerce')

                df_combined.drop_duplicates(inplace=True)

                grouping_cols = ['patient_name']
                column_names_primary = [col for col in df_combined.columns if col not in grouping_cols]

                health_related, personal = [], []

                for col in column_names_primary:
                    result = predict_column_type(col)
                    (health_related if result == "health_related" else personal).append(col)

                grouped = df_combined.groupby('patient_name')
                result_rows = []

                for name, group in grouped:
                    group_sorted = group.sort_values(by='patient_admitDate', ascending=True) if 'patient_admitDate' in group.columns else group
                    latest = group_sorted.iloc[-1]
                    row = {'patient_name': name}

                    for col in personal:
                        if col in group_sorted.columns:
                            row[col] = latest[col]

                    for col in health_related:
                        if col in group_sorted.columns:
                            merged_vals = group_sorted[col].dropna().astype(str)
                            merged_set = set()
                            for val in merged_vals:
                                split_vals = [v.strip() for v in val.split(',')]
                                for item in split_vals:
                                    if item.lower() != 'null' and item:
                                        merged_set.add(item)
                            row[col] = ', '.join(sorted(merged_set))

                    result_rows.append(row)

                df_cleaned = pd.DataFrame(result_rows)
                cleaned_csv_path = f"C:/Users/ruthv/Downloads/{existing_table}_cleaned.csv"
                df_cleaned.to_csv(cleaned_csv_path, index=False)

                with connection.cursor() as cursor:
                    cursor.execute(f'DELETE FROM public."{existing_table}"')

                data_tuples = [tuple(row) for row in df_cleaned.itertuples(index=False, name=None)]
                if data_tuples:
                    with connection.cursor() as cursor:
                        insert_query = f'''
                        INSERT INTO public."{existing_table}" 
                        ({', '.join(f'"{col}"' for col in df_cleaned.columns)}) 
                        VALUES %s
                        '''
                        execute_values(cursor, insert_query, data_tuples)

                messages.success(request, "Data successfully cleaned and updated in the existing table!")

        return render(request, 'accounts/data.html', {
                    'message': "Data cleaned and uploaded successfully!"
                })

    return render(request, 'accounts/data.html')

def readmore_view(request):
    if 'username' not in request.session:
        return redirect('login')
    return render(request, 'accounts/readmore.html')

def terms_view(request):
    if 'username' not in request.session:
        return redirect('login')
    return render(request, 'accounts/terms.html')

def contact_view(request):
    if 'username' not in request.session:
        return redirect('login')
    return render(request, 'accounts/contact.html')

def register_view(request):
    if request.method == 'POST':
        hospital_name = request.POST['HospitalName']
        email = request.POST['email']
        address = request.POST['address']
        license_number = request.POST['license_number']
        hospital_type = request.POST['hospital_type']
        num_beds = request.POST['num_beds']
        services = request.POST.getlist('services')  # List of selected checkboxes
        website = request.POST.get('website', '')  # Optional field
        supervisor_name = request.POST['supervisor_name']
        supervisor_contact = request.POST['supervisor_phone']
        emergency_contact = request.POST['emergency_contact']
        hospital_license = request.FILES['hospital_license']  # Handle file upload
        username = request.POST['username']
        password = request.POST['password']
        confirm_password = request.POST['confirm_password']

        hospital_license_content = hospital_license.read()
        hospital_license_content =  psycopg2.Binary(hospital_license_content);
        
        # Password confirmation check
        if password != confirm_password:
            return render(request, 'accounts/register.html', {'error': "Passwords do not match."})

        hashed_password = make_password(password)

        # Convert services list to a string for storage
        services_str = ', '.join(services)  # If services is a list of strings

        # Insert hospital data into Hospital_Data table
        with connection.cursor() as cursor:
            cursor.execute("""
            INSERT INTO public."Hospital_Data" 
            (hospital_name, email, address, license_number, hospital_type, num_beds, services, website, 
            supervisor_name, supervisor_contact, emergency_contact, hospital_license, username, password) 
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
        """, [
            hospital_name, email, address, license_number, hospital_type, num_beds, services_str, website,
            supervisor_name, supervisor_contact, emergency_contact, hospital_license_content, username, hashed_password
        ])

        # Insert user credentials into MedSync_Auth table
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public."MedSync_Auth" (username, password) 
                VALUES (%s, %s)
            """, [username, hashed_password])

        return redirect('home')  # Redirect to login after successful registration

    return render(request, 'accounts/register.html')
