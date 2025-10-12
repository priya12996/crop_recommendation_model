from flask import Flask, render_template, request, jsonify
import os
import requests

app = Flask(__name__)

# Directory to save uploaded images
UPLOAD_FOLDER = "static/uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# Dummy crop data
crops = ["Wheat", "Rice", "Maize", "Corn", "Barley", "Soybean", "Cotton", "Sugarcane", "Tomato", "Potato", "Millets"]
crop_data = [
    {"Crop": "Wheat", "Temperature": 25, "Soil Type": "Loamy,Peaty", "Yield": 3000},
    {"Crop": "Rice", "Temperature": 30, "Soil Type": "Clay,Peaty", "Yield": 3500},
    {"Crop": "Maize", "Temperature": 27, "Soil Type": "Sandy,Peaty", "Yield": 2800},
    {"Crop": "Corn", "Temperature": 26, "Soil Type": "Loamy,Peaty", "Yield": 3200},
    {"Crop": "Barley", "Temperature": 22, "Soil Type": "Clay,Peaty", "Yield": 3100},
    {"Crop": "Soybean", "Temperature": 28, "Soil Type": "Sandy,Peaty", "Yield": 2900},
    {"Crop": "Cotton", "Temperature": 32, "Soil Type": "Loamy,Sandy", "Yield": 3300},
    {"Crop": "Sugarcane", "Temperature": 35, "Soil Type": "Clay,Peaty", "Yield": 4000},
    {"Crop": "Tomato", "Temperature": 24, "Soil Type": "Sandy,Peaty", "Yield": 2500},
    {"Crop": "Potato", "Temperature": 20, "Soil Type": "Loamy,Peaty", "Yield": 2800},
    {"Crop": "Millets", "Temperature": 28, "Soil Type": "Sandy,Loamy", "Yield": 2600}
]

# Store added crops
saved_crops = []

@app.route("/")
def index():
    return render_template("index.html", crops=crops, crop_data=crop_data)

@app.route("/add_crop", methods=["POST"])
def add_crop():
    data = request.get_json()
    crop = data.get("crop")
    if crop:
        saved_crops.append(crop)
    return jsonify({"saved_crops": saved_crops})

@app.route("/get_fertilizer")
def get_fertilizer():
    crop = request.args.get("crop")
    print(f"Fertilizer request received for crop: {crop}")  # Debugging
    recommendations = {
        "Wheat": "Urea, DAP, Potash, Superphosphate",
        "Rice": "Ammonium sulfate, Zinc sulfate",
        "Maize": "NPK (12:32:16), Urea, Ammonium Nitrate",
        "Barley": "Nitrogen-rich fertilizers, phosphate",
        "Millets": "Compost, Vermicompost",
        "Sugarcane": "Urea, Potassium chloride, Zinc, Magnesium",
        "Cotton": "NPK (20:20:0), Nitrogen, Sulphur, Zinc",
        "Soybean": "Phosphate, Calcium, Potassium, Potash",
        "Sunflower": "Nitrogen, Sulfur",
        "Mustard": "Potassium nitrate, Boron",
        "Pulses": "Phosphatic fertilizers",
        "Tea": "Ammonium sulfate, Rock phosphate",
        "Coffee": "Compost, NPK",
        "Fruits": "Micronutrients mix",
        "Vegetables": "Organic compost, NPK",
        "Corn": "Urea, Phosphate",
        "Tomato": "Calcium Nitrate, Magnesium Sulfate",
        "Potato": "Sulfur, Phosphorus"
    }
    return jsonify({"fertilizer": recommendations.get(crop, "No recommendation available")})

@app.route("/get_pesticide")
def get_pesticide():
    crop = request.args.get("crop")
    print(f"Pesticide request received for crop: {crop}")  # Debugging
    recommendations = {
        "Wheat": "Chlorpyrifos, Cypermethrin",
        "Rice": "Cartap hydrochloride, Buprofezin",
        "Maize": "Atrazine, Metolachlor",
        "Barley": "Lambda-cyhalothrin",
        "Sugarcane": "Imidacloprid",
        "Cotton": "Malathion, Carbaryl",
        "Soybean": "Thiamethoxam, Lambda-cyhalothrin",
        "Tomato": "Spinosad",
        "Potato": "Dimethoate",
        "Millets": "Neem oil spray",
        "Groundnut": "Hexaconazole",
        "Sunflower": "Spinosad",
        "Mustard": "Dimethoate",
        "Pulses": "Profenophos, Quinalphos",
        "Tea": "Copper oxychloride",
        "Coffee": "Copper sulfate",
        "Fruits": "Neem-based pesticides",
        "Vegetables": "Cypermethrin, Mancozeb"
    }
    return jsonify({"pesticide": recommendations.get(crop, "No recommendation available")})

@app.route("/get_weather",methods=["GET"])
def get_weather():
    try:
        api_key = '0373f8355d59dc009ede962a612b0b32'
        city = request.args.get("city")

        if not city:
            return jsonify({"error": "City name is required"}), 400

        # lat = request.args.get("lat")
        # lon = request.args.get("lon")

        # if not lat or not lon:
        #     return jsonify({"error": "Missing coordinates"}), 400

        url = f"http://api.openweathermap.org/data/2.5/weather?q={city}&appid={api_key}&units=metric"
        response = requests.get(url)
        data = response.json()
          
          
        # Check if the API returned an error
        if response.status_code != 200:
            return jsonify({"error": data.get("message", "Unable to fetch weather data")}), response.status_code

        # Extract relevant weather data
        weather = {
            "city": data["name"],
            "country": data["sys"]["country"],
            "temperature": data["main"]["temp"],
            "description": data["weather"][0]["description"],
            "humidity": data["main"]["humidity"],
            "wind_speed": data["wind"]["speed"]
        }
        # print(f"Weather API response: {data}")  # Debugging

        # weather = {
        #     "location": data["location"]["name"],
        #     "description": data["current"]["condition"]["text"],
        #     "temperature": data["current"]["temp_c"],
        #     "alert": None
        # }
        return jsonify(weather)

    except Exception as e:
        print(f"Error fetching weather: {e}")  # Debugging
        return jsonify({"error": "Unable to fetch weather data."}), 500

@app.route("/recommend_crops", methods=["POST"])
def recommend_crops():
    try:
        data = request.get_json()
        soil_type = data.get("soil_type", "").strip().lower()
        temperature = float(data.get("temperature", 0))

        print(f"Received request - Soil: {soil_type}, Temperature: {temperature}°C")  # Debug logging

        # More flexible recommendation logic
        TEMP_TOLERANCE = 5  # Temperature tolerance of ±5°C
        recommendations = []

        for crop in crop_data:
            crop_soil_types = [s.strip().lower() for s in crop["Soil Type"].split(",")]
            temp_diff = abs(crop["Temperature"] - temperature)
            
            print(f"Checking {crop['Crop']} - Soil Types: {crop_soil_types}, Target Temp: {temperature}°C, Crop Temp: {crop['Temperature']}°C, Diff: {temp_diff}°C")  # Debug

            if (soil_type in crop_soil_types) and (temp_diff <= TEMP_TOLERANCE):
                recommendations.append(crop["Crop"])

        print(f"Found recommendations: {recommendations}")  # Debug logging

        return jsonify({"recommended_crops": recommendations})

    except Exception as e:
        print(f"Error in recommend_crops: {str(e)}")  # Error logging
        return jsonify({"error": "Failed to process recommendation request"}), 500

@app.route("/upload_crop_image", methods=["POST"])
def upload_crop_image():
    if "crop-image" not in request.files:
        return jsonify({"error": "No file part"}), 400

    file = request.files["crop-image"]

    if file.filename == "":
        return jsonify({"error": "No selected file"}), 400

    if file:
        try:
            # Save the file to the upload folder
            file_path = os.path.join(app.config["UPLOAD_FOLDER"], file.filename)
            file.save(file_path)
            print(f"File saved at: {file_path}")  # Debugging
            return jsonify({"message": "Image uploaded successfully!", "file_path": file_path})
        except Exception as e:
            print(f"Error saving file: {e}")  # Debugging
            return jsonify({"error": "Failed to upload image"}), 500

    return jsonify({"error": "Failed to upload image"}), 500

@app.route("/get_soil_recommendation", methods=["GET"])
def get_soil_recommendation():
    crop = request.args.get("crop")

    # Dummy data for soil recommendations
    soil_recommendations = {
        "Wheat": "Loamy",
        "Rice": "Clay",
        "Maize": "Sandy",
        "Barley": "Clay",
        "Millets": "Sandy",
        "Sugarcane": "Clay",
        "Cotton": "Loamy",
        "Soybean": "Sandy",
        "Groundnut": "Sandy",
        "Sunflower": "Loamy",
        "Mustard": "Clay",
        "Pulses": "Loamy",
        "Tea": "Sandy",
        "Coffee": "Loamy",
        "Fruits": "Loamy",
        "Vegetables": "Loamy"
    }

    if crop in soil_recommendations:
        return jsonify({"crop": crop, "recommended_soil": soil_recommendations[crop]})
    else:
        return jsonify({"error": "No soil recommendation available for this crop"}), 404

@app.route("/get_insurance_info", methods=["GET"])
def get_insurance_info():
    try:
        # Dummy data for crop insurance plans
        insurance_plans = {
            "Wheat": {"premium_rate": 2, "coverage": "₹50,000/ha"},
            "Rice": {"premium_rate": 3, "coverage": "₹60,000/ha"},
            "Maize": {"premium_rate": 2.5, "coverage": "₹45,000/ha"},
            "Barley": {"premium_rate": 2, "coverage": "₹40,000/ha"},
            "Soybean": {"premium_rate": 3, "coverage": "₹55,000/ha"},
            "Cotton": {"premium_rate": 4, "coverage": "₹70,000/ha"},
            "Sugarcane": {"premium_rate": 1.5, "coverage": "₹30,000/ha"},
            "Tomato": {"premium_rate": 3.5, "coverage": "₹50,000/ha"},
            "Potato": {"premium_rate": 2.5, "coverage": "₹40,000/ha"},
            "Millets": {"premium_rate": 2.8, "coverage": "₹45,000/ha"}
        }

        # Get and validate parameters
        crop = request.args.get("crop")
        land_area = request.args.get("land_area", type=float)

        print(f"Received request - crop: {crop}, land_area: {land_area}")  # Debug logging

        if not crop:
            return jsonify({"error": "Crop parameter is required"}), 400
        
        if crop not in insurance_plans:
            return jsonify({"error": f"Invalid crop. Available crops: {list(insurance_plans.keys())}"}), 400

        if not land_area:
            return jsonify({"error": "Land area parameter is required"}), 400

        if land_area <= 0:
            return jsonify({"error": "Land area must be greater than 0"}), 400

        # Calculate premium
        premium_rate = insurance_plans[crop]["premium_rate"]
        premium = (premium_rate / 100) * land_area * 1000  # Assuming ₹1000/ha as base rate

        response = {
            "crop": crop,
            "land_area": land_area,
            "premium_rate": f"{premium_rate}%",
            "coverage": insurance_plans[crop]["coverage"],
            "calculated_premium": f"₹{premium:.2f}"
        }
        
        print(f"Calculated response: {response}")  # Debug logging
        return jsonify(response)

    except Exception as e:
        print(f"Error in get_insurance_info: {str(e)}")  # Error logging
        return jsonify({"error": "Internal server error"}), 500

@app.route("/get_crop_months", methods=["GET"])
def get_crop_months():
    crop = request.args.get("crop")
 
    # Dummy data for planting and harvesting months
    crop_months = {
        "Wheat": {"planting": "November", "harvesting": "April"},
        "Rice":  {"planting": "June", "harvesting": "October"},
        "Maize": {"planting": "July", "harvesting": "November"},
        "Barley":{"planting": "October", "harvesting": "March"},
        "Sugarcane":{"planting": "February", "harvesting": "December"},
        "Cotton":  {"planting": "April", "harvesting": "September"},
        "Soybean": {"planting": "June", "harvesting": "October"},
        "Tomato": {"planting": "August", "harvesting": "December"},
        "Potato":  {"planting": "October", "harvesting": "February"},
        "Millets": {"planting": "June-July", "harvesting": "October-November"},
        "Mustard": {"planting": "October-November", "harvesting": "February-March"},
        "Pulses": {"planting": "October-November", "harvesting": "February-March(Gram and masoor)"},
        "Sunflower": {"planting": "June-July", "harvesting": "September-October(Kharif)"}
    }

    if crop in crop_months:
        months = crop_months[crop]
        return jsonify({
            "crop": crop,
            "planting_month": months["planting"],
            "harvesting_month": months["harvesting"]
        })
    else:
        return jsonify({"error": f"No planting/harvesting time information available for {crop}"}), 404

@app.route("/detect_disease", methods=["POST"])
def detect_disease():
    file = request.files.get("crop-image")
    symptoms = request.form.get("symptoms")  # Get symptoms from the form
    
    if not file and not symptoms:
        return jsonify({"error": "Please provide either an image or describe the symptoms."}), 400
    if  file  and file.filename != "":
        try:
             api_url = "https://api.plant.id/v2/identify"
             api_key = "a9L8yyUPiNYHHaMnV1UqAqMqavAlIEJD7mV6PuKeo3UseiW5u1"

            # Prepare the request
             files = {"images": file.read()}
             headers = {"Authorization": f"Bearer {api_key}"}
             response = requests.post(api_url, files=files, headers=headers)

            # Parse the response
             data = response.json()
             if "suggestions" in data:
                disease = data["suggestions"][0]["plant_details"]["disease"]["name"]
                treatment = data["suggestions"][0]["plant_details"]["disease"]["treatment"]
                return jsonify({
                    "disease": disease,
                    "treatment": treatment,
                    "method": "Image-based detection"
                })
             else:
                return jsonify({"error": "No disease detected"}), 404


        except Exception as e:
            print(f"Error processing file: {e}")
            return jsonify({"error": "Failed to process image"}), 500

    if symptoms:
        try:
            # Dummy logic for symptom-based disease detection
            if "yellow leaves" in symptoms.lower():
                detected_disease = "Nitrogen Deficiency"
                treatment = "Apply nitrogen-rich fertilizers like urea."
            elif "brown spots" in symptoms.lower():
                detected_disease = "Leaf Spot"
                treatment = "Use fungicides like Chlorothalonil."
            elif "wilting" in symptoms.lower():
                detected_disease = "Fusarium Wilt"
                treatment = "Use resistant crop varieties and improve soil drainage."
            elif "stunted growth" in symptoms.lower():
                detected_disease = "Phosphorus Deficiency"
                treatment = "Apply phosphorus-rich fertilizers like DAP."
            elif "leaf curling" in symptoms.lower():
                detected_disease = "Aphid Infestation"
                treatment = "Use insecticides like Imidacloprid."
            elif "white powdery coating" in symptoms.lower():
                detected_disease = "Powdery Mildew"
                treatment = "Use fungicides like Sulfur or Potassium Bicarbonate."
            elif "black mold" in symptoms.lower():
                detected_disease = "Sooty Mold"
                treatment = "Control the insect pests causing the mold (e.g., aphids)."
            else:
                detected_disease = "Unknown Disease"
                treatment = "Consult an agricultural expert."

            return jsonify({
                "disease": detected_disease,
                "treatment": treatment,
                "method": "Symptom-based detection"
            })
        except Exception as e:
            print(f"Error processing symptoms: {e}")
            return jsonify({"error": "Failed to process symptoms"}), 500

    return jsonify({"error": "Failed to detect disease"}), 500
    
    
@app.route("/get_crop_prices", methods=["GET"])
def get_crop_prices():
    # Dummy crop price data
    crop_prices = {
        "Wheat": "₹20/kg",
        "Rice": "₹25/kg",
        "Maize": "₹18/kg",
        "Barley": "₹22/kg",
        "Soybean": "₹40/kg",
        "Cotton": "₹50/kg",
        "Sugarcane": "₹3/kg",
        "Tomato": "₹15/kg",
        "Potato": "₹10/kg",
        "Millets": "₹35/kg"
    }
    return jsonify({"crop_prices": crop_prices})

@app.route("/get_weather_alerts", methods=["GET"])
def get_weather_alerts():
    # Dummy weather alert data
    alerts = [
        {"type": "Storm", "message": "Heavy storm expected tomorrow."},
        {"type": "Rainfall", "message": "Heavy rainfall expected in the next 3 days."}
    ]
    return jsonify({"alerts": alerts})

@app.route("/get_value_addition", methods=["GET"])
def get_value_addition():
    crop = request.args.get("crop")

    # Dummy data for value addition ideas
    value_addition_ideas = {
        "Wheat": "Produce wheat flour, bread, or pasta.",
        "Rice": "Process into rice flour, rice bran oil, or puffed rice.",
        "Maize": "Make cornflakes, popcorn, or corn oil.",
        "Barley": "Use for malt production or barley flour.",
        "Soybean": "Produce soy milk, tofu, or soy protein.",
        "Cotton": "Process into cotton fabric or cottonseed oil.",
        "Sugarcane": "Produce jaggery, sugar, or ethanol.",
        "Tomato": "Make tomato paste, ketchup, or dried tomatoes.",
        "Potato": "Produce potato chips, starch, or frozen fries."
    }

    if crop in value_addition_ideas:
        return jsonify({"crop": crop, "value_addition": value_addition_ideas[crop]})
    else:
        return jsonify({"error": "No value addition ideas available for this crop"}), 404

@app.route("/get_crop_rotation", methods=["GET"])
def get_crop_rotation():
    current_crop = request.args.get("current_crop")
    # Dummy crop rotation data
    crop_rotation = {
        "Wheat": "Soybean",
        "Rice": "Maize",
        "Maize": "Barley",
        "Barley": "Potato",
        "Soybean": "Wheat",
        "Cotton": "Tomato",
        "Sugarcane": "Rice"
    }
    next_crop = crop_rotation.get(current_crop, "No recommendation available")
    return jsonify({"current_crop": current_crop, "next_crop": next_crop})

@app.route("/irrigation_schedule", methods=["POST"])
def irrigation_schedule():
    data = request.get_json()
    crop = data.get("crop")
    weather = data.get("weather")

    if not crop or not weather:
        return jsonify({"error": "Crop and weather are required fields."}), 400

    if weather == "Rainy":
        schedule = f"No irrigation needed for {crop} due to rainy weather."
    else:
        schedule = f"Irrigate {crop} every 3 days."

    return jsonify({"irrigation_schedule": schedule})

@app.route("/get_user_profile", methods=["GET"])
def get_user_profile():
    username = request.args.get("username")
    if not username:
        return jsonify({"error": "Username is required"}), 400
    
    try:
        # In a real app, this would be a database query
        # For now, we'll use a dummy response
        user_data = {
            "username": username,
            "email": f"{username}@example.com",  # Dummy email
            "phone": "1234567890"  # Dummy phone
        }
        return jsonify(user_data)
    except Exception as e:
        return jsonify({"error": "Failed to fetch user data"}), 500

if __name__ == "__main__":
    app.run(debug=True)