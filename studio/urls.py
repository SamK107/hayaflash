from django.urls import path

from . import views

app_name = "studio"

urlpatterns = [
    path("", views.home, name="home"),
    path("boutiques/", views.pick, name="pick"),
    path("import/", views.upload, name="upload"),
    path("charte/", views.brand, name="brand"),
    path("photo/<int:pk>/", views.photo, name="photo"),
    path("photo/<int:pk>/traiter/", views.process, name="process"),
    path("photo/<int:pk>/supprimer/", views.delete_asset, name="delete_asset"),
    path("creation/<int:pk>/supprimer/", views.delete_creation, name="delete_creation"),
    path("traitement/<int:pk>/", views.job_status, name="job_status"),
    path("fichier/<str:kind>/<int:pk>/", views.file, name="file"),
]
