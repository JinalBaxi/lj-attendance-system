@echo off
echo ============================================
echo   LJ University Attendance Warning System
echo ============================================
echo.
echo Starting the application...
echo.
cd /d "D:\jinal\claude project"
python -m streamlit run app.py --server.port 8501
pause
